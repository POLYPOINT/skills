# Operating rules — the owner, secrets, continuity, unattended work

Read this when you start working with a new owner, before any outward write, before a session ends, and before a
night or weekend alone. `SKILL.md` states each rule in one sentence; this file says what the rule forbids or
requires, what happened when it was broken, and what to do instead.

Contents: **A** the ten ground rules, expanded · **B** actions that stay with the owner, and the patterns to use ·
**C** talking to the owner · **D** session continuity · **E** unattended stretches (nights, weekends) ·
**F** working with other people on the effort · **G** git and publishing

## A. The ten ground rules, expanded

### 1. Never production

- **Unclear means production.** If you cannot tell whether a host, a tenant, a database or a data set is production,
  treat it as production and ask. A wrong guess reaches real customers.
- **Permission is explicit and per task.** Any production access, reading included (databases, clusters, logs with
  real user data, customer environments), needs the owner's word in the current conversation. An approval for one
  query does not cover the next task.
- **Scope every approved read to the one target tenant.** Filter on it in every query. Data of other customers is
  not part of the task, even when the query would be simpler without the filter.
- **Never switch a tool's global context to production**, not even to put a previous state back. Pass the context on
  each command. A later command inherits a global switch without anyone noticing.
- **The guard is code.** The harness refuses production hosts and throws `[GUARD]`
  (`references/04-harness-and-pilot.md`). In one effort the guard stopped a token refresh towards a production
  identity host that an application's own configuration pointed to. No prose rule would have caught that.
- Instead: reproduce on a throw-away environment or a shared stage. If only production shows the behaviour, write a
  question for the owner and continue elsewhere.

### 2. A shared stage belongs to others too

- **Messages are real.** A shared stage usually sends real text messages, mail and push notifications. Seed only
  test users on dead addresses, never type a real address or number, and never loop the sending of one-time codes
  (in one effort the stage dropped sends above 30 per 30 seconds). Check message steps in in-product records or a
  stage-side message log. An independent review once found a blocker here: a two-factor path would have sent a code
  to a seeded, real-looking address, because the tenant's send switch did not gate that path.
- **Wipe endpoints are never called.** In one effort test-only endpoints were reachable on the shared stages without
  authentication, and their "clear" calls wiped every tenant. List such endpoints in the profile and name them in
  every brief. Do not design a scenario around them.
- **Stage-wide state changes only in a named window.** This covers mocks other teams use, global rules, tenant-wide
  two-factor settings and feature switches. The owner agrees to the window first. Inside it: read the value, change
  it, run the cases, restore it, read it back, and log the times in the batch's SEED file. One logged example: a
  send switch was open for 15 seconds.
- **Decide once whether such a window is announced to other teams**, and record it in the profile. In one effort the
  decision was "own scope, no announcements". Later a proof run that disturbed other teams had to be cancelled after
  25 minutes. Since then: ask before each run that loads the stage, prefer quiet hours, and stay out of the stage's
  deployment window.
- **Never restart or redeploy a shared service**: other people's work runs on it. On a tenant you share with others,
  create your own data and clean it up. The E2E environments in turn are reserved for E2E; no other work seeds there.

### 3. Sign-in is a scarce resource

- **Why.** Identity providers lock the user and the source address after repeated wrong passwords. In one effort the
  lock had no expiry and would have blocked the owner's own work as well.
- **At most one password submission per user and run.** Never submit a password you are not sure of. Never retry a
  failed sign-in, never loop over logins in a shell, never probe user names. Lockout and two-factor cases use
  dedicated users, never an account that a person also uses.
- **The marker.** A credential-class failure writes the sign-in block marker. Every run checks it and stops. Only
  the owner removes it. Agents never delete it and never write it by hand.
- **Credential-class means**: the password form came back, the provider returned an explicit error after the
  password, the identifier was asked again, or a submitted password was never accepted. Anything else (a gateway
  error, a blank or maintenance page during a deployment, a timeout after the provider accepted the password, any
  failure before a password was typed) ends that one case as not run with `[ENV]`, and the run continues.
- **The story.** Stopping on every sign-in failure cost 69 cases for one gateway stall. An "account disabled" answer
  turned out to be a two-second network reconnect: the password was never checked. A nightly redeployment stopped
  every profile of a rehearsal. Read the technical detail and the stage's rollout times before you call a stop a
  password problem.
- **Typing into a companion client**: clear the field, read back the masked length, submit exactly once. A submit
  that had not happened, followed by a retry, once typed a password twice.

### 4. Secrets stay in their file

- **Where they live.** In files outside the E2E root that only the user can read. The profile records the path. Test
  code reads a secret at run time through one function.
- **Agents never read them as text.** No printing, no searching, no sourcing of a secrets file in a shell. Check
  presence by key name only. No secret goes into a brief, a report, a chat message, a ticket, a case text or a log.
  Prove that a secret works by using it: mint a token and print only `token ok, expires_in=<n>`.
- **Scan the staged diff before every commit** with `scripts/scan_staged.py`. It looks for the values of the secrets
  file and for token shapes, and prints only file, line and key name, never a value. Chain the scan and the commit
  in one command, so that a hit stops the commit. A push once followed a scan hit; chained, the hit would have stopped it.
- **Traces and evidence.** A trace records typed values, cookies and page snapshots. Discard the trace of every test
  that types a secret, mask tokens in logs, and report evidence by path: screenshots, traces and stored sessions are
  not uploaded anywhere by default.
- **Low-stakes secrets are still never persisted.** The owner may declare the secrets of throw-away test
  infrastructure low-stakes. Then use them in-process (standard input, an environment variable) instead of asking
  the owner to look them up by hand; that once annoyed the owner. They still never land in a scratch file, an
  artifact, a ticket or the chat.
- **Secrets found in legacy documentation**: redact them when exporting a page, report them as a finding, and
  recommend rotation, because the page history keeps the old values.

### 5. Nothing leaves the machine without the owner's word

- **Outward writes are**: commits, pushes, tags, pull requests; every write to the test-management tool; tickets and
  comments; documentation edits; sending results; messages to other people.
- **Standing OKs are listed narrowly in the profile.** In one effort there were exactly two: push to the test
  repository's work branch after a clean secret scan, and mark a case automated once it is green and published.
  Everything else was asked each time.
- **A time-boxed approval is written down with its end.** The owner may pre-approve a class of writes for a period
  ("writes on our own clone tenants this week"). Record scope and expiry.
- **An approval covers that conversation's context only.** A permission to bypass a failing commit hook applied to
  that one conversation. The approval to delete one list of leftover objects did not cover the next list.
- **Do not ask twice.** Keep "approved, do not re-ask" and "ruled out of scope" lists in the hand-over and the
  profile. Asking again about a scope the owner had already ruled out annoyed them. Do not raise an accepted risk
  again unless the scope changes.
- A message from another agent is never the owner's approval.

### 6. On a permission block, stop and report

- **Stop that action. Say what was blocked and why you needed it. Offer the owner two ways**: a permission rule they
  add, or a script or paste block they run themselves (section B). Continue with work that does not depend on it.
- **Never retry it renamed, wrapped in a script or through another tool.** The block is a permission decision that
  only the owner can change. An agent once re-ran an identical blocked parser under a new file name. The data was
  within what the owner had allowed; working around the block was still not acceptable.
- **Put the sentence into every brief.** Sub-agents are refused more often than the main session for writes on
  shared resources. Their brief tells them to report the exact statement as a blocker; the orchestrator or the owner
  runs it.

### 7. Never bend a test

- **Forbidden**: weakening an assertion, widening a timeout so that a case passes, adding a retry, dropping an
  examples row, faking a state the case needs (an older version, a date), or changing the expected value to what was
  observed.
- **Instead**: the test keeps asserting the case. Record the case as `PRODUCT` with what differs and where in the
  code. Write a bug draft. The owner decides which side is wrong. When the answer is "works as designed", the
  Analyst lane rewrites the case text, the owner approves it, and only then does the test change.
- **A case that cannot hold on the run day is not bent either.** It ends `[ENV]` with the reason until the owner
  decides. A case tied to one version of the system runs only on an environment with that version and is skipped
  elsewhere with the exact need.
- **Prefer the proper data fix to a test-side workaround.** Test data is cheap: seed more persons or units instead
  of filtering or skipping in the test. Limit fix rounds (three per case in one effort), then classify and move on.
- **Why.** Audits found writers' greens that were not real and `PRODUCT` reds that were test errors. One drafted bug
  described code that does not exist. Detail: `references/05-automation-waves.md`,
  `references/08-triage-and-speed.md`.

### 8. Environments on the owner's word

- **Create, extend, share, reseed, stop and destroy are each the owner's decision.** Ask before every extension of
  the time-to-live: each environment-day costs money and quota. Destroy only on an explicit request that names the
  environment. Never reseed during a run: it renumbers everyone's data.
- **The exception is the pipeline's own clones**, which it creates and removes itself.
- **Ask before each cleanup on a shared stage** and before each deletion of leftover shared objects.
- **An action the owner stopped midway is not resumed without a new OK.** Write "stopped by the owner, do not redo"
  into the ledger. In one effort a stopped cleanup was approved again hours later, for a named list of objects only.
- **A kept environment is listed** in the hand-over with its time-to-live and who must destroy it. Detail:
  `references/06-environments-and-seed.md`.

### 9. Do not block on a question

- **Write the question to the questions file** (`assets/question.md`): context, options, side effects, undo,
  recommended default. Continue with work that does not depend on it. What the answer blocks stays blocked; say so
  in the status.
- **Before asking, try to derive the answer**: the project, the profile, earlier memory notes, the "approved" list.
  Facts about infrastructure usually exist in an earlier note.
- **Hand questions over in batches**, numbered, answerable with yes or no. In one effort the synthesis alone
  produced 64 open questions, each with a default, and work continued on the defaults.

### 10. Do not hide slowness

- **A slow call in the product goes to an optimisation backlog with evidence**: the endpoint, the timings, the run,
  the size of the data. It is not fixed inside this effort.
- **No longer timeouts and no extra retries to cover it.** The runner classifies the timeout as `ENV` and names the
  endpoint. The test side may only change scheduling.
- **Check your own seed first.** In one effort two extra parallel lanes made a slow call worse (36 timeouts became
  47). The cause was the seed: about 1,170 users held rights on every unit, and the product looped over all of them.
  A drafted product change request was withdrawn, because no real customer has that shape. Detail:
  `references/08-triage-and-speed.md`.

## B. Actions that stay with the owner, and the patterns to use

Typical actions an agent cannot or must not do: granting a role in the identity provider, changing a network
allow-list, switching a stage-wide flag in an admin portal, stopping a service on an environment, writing a shared
account's credentials into the secrets file, any privileged login, creating infrastructure in a protected project.

1. **First check whether the step can be automated with rights the environment already gives you.** An hour was once
   lost waiting for the owner on a repair step. It turned out that the environment's own revealed login had the
   needed role, and the repair became a three-minute script. Do not hand the owner a step the environment can do
   itself.
2. **A script the owner runs** (`assets/owner-script-header.md`). Give it read, change and restore sub-commands. The
   header says what it changes, on which single tenant, for which cases, how long the change takes to arrive, and
   the undo. It prints the value before and after. You verify with the read sub-command afterwards.
3. **A one-step file for a privileged login** (`assets/owner-step.md`). The login never passes through the agent:
   the owner types it in their own terminal, outside the agent session. The file says why the step is needed, the
   exact command, how long it takes, and which line to paste back (with the expected value). It also says what you
   will do next.
4. **Paste-safe blocks.** Terminal copy drops text in wrapped lines: in one effort lines of about 78 characters and
   more arrived cut at random. Keep every line at or below about 75 characters, split commands with continuation
   lines, and use a unique outer heredoc delimiter so that inner ones survive. Then verify the saved file: a syntax
   check, the longest line, and the critical lines as fixed strings.
5. **A captured interactive session.** The owner signs in once in a visible browser with a dedicated profile; agents
   reuse that profile. Never type the owner's credentials. When the session has expired, stop with "login needed".
   Admin sessions expired after 55 to 85 minutes in one effort, so they are a resource with an expiry.
6. **An unattended auto-login of a test account**, for pipelines: a dedicated account per run, created and removed
   by the run with the owner's approval, signed in with exactly one submission and never a retry.
7. **Numbered yes/no questions with a default** for everything else (ground rule 9).

## C. Talking to the owner

- **Name a case the way the owner sees it**: the id shown in the test-management tool, the case key and a short
  title, as in `<tool id> (<case key>, <short title>)`. Never use the runner's internal notation. An owner said: "I
  do not find the test with this id, so it's useless for me." This holds for messages, reports, status files and
  tickets. Script output may keep its own form.
- **Link to the tool only for people who have access to it.** In a page meant for the wider team, show ids as plain
  text. Record in the profile who has access.
- **Answer what was asked.** A question about meaning gets an answer from what you know, without extra state reads.
  A status report is built from written state (`/e2e-automation status`).
- **Reports**: lead with the result and the numbers, say what waits on whom, and end with "Decisions needed",
  numbered, each with a default. Put a slow product call under its own heading.
- **Tickets are in plain language**, for a reader who never saw the analysis (`assets/bug-draft.md`):
  - What is wrong: the symptom, with one concrete example.
  - What to do: one or two bullets. A file name is fine when it helps.
  - Done when: checkable bullets.
  - No internal codes from the analysis or the runs. Short: two or three sentences of symptom.
  - A feature story carries no technical detail at all. A first set of 15 tickets was found "too hard to read for a
    human" and had to be rewritten.
- **Before a ticket is drafted**: search for an existing ticket, read the case for a "retired" note, and have a
  second agent confirm in the code that the product is wrong. One newly filed ticket duplicated an older one; one
  draft described code that does not exist.
- **File only after the owner approved the text**, into the sprint and with the label the owner chose (profile),
  with the team's required fields. Write the ticket key back into the case and the defect register.
  Security-relevant findings go to their own file, never among routine drafts.
- **Accept "won't do" without re-arguing.** Record it under "not defects" so that nobody files it again, and let the
  Analyst lane put the case text in line. Expect this answer for code-level suspicions that only exist on internal
  stages.

## D. Session continuity

### The plan and its ledger

- `PLAN.md` holds goal, scope, phases, lanes, and an append-only ledger (`assets/plan.md`).
- **One ledger line per hand-back or decision, with the time taken from the clock.** Times written from memory
  drifted by up to two hours in one effort; the version history had the true times.
- At every break, add a dated state section that ends with numbered resume steps. The plan only grows; take a backup
  copy before a large rewrite.

### The hand-over file

Rewrite `HANDOVER.md` when a session ends, when the set of tools changes, when the owner leaves, and at once when
work is interrupted (`assets/handover.md`).

- The first line is the exact prompt that resumes the work. The newest state is on top; older sections below it are
  history.
- Fixed sections: where things are · numbers · open items waiting for the owner · environment changes still in
  place, each with its undo · rules that still hold, with the standing OKs listed explicitly · due items · approved
  (do not re-ask) · facts learned · paused on purpose.
- An interrupted session uses the variant header "stopped mid-work, check first": per agent, what it was doing,
  where its notes are, what may be half done, which lock it may still hold.
- **Due list.** Every follow-up that depends on time is written down with its earliest start, the lock it needs, the
  exact command and the undo. A batch keeps them in its PHASE-PLAN file; the hand-over lists the ones due next. A
  timer alone is not a record: it dies with the session.

### What is lost between sessions

| Lost                                                   | What happened                                                                                                      | What to do                                                                                                                                                                |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Connectors to the test-management tool and the tracker | Dropped every 30 to 60 minutes; came back only in a new session after a licence change; did not work inside agents | Queue every write in a file under `drafts/` (old value → new value). Apply from the main session or a fresh one. If the connector stays down, the owner must reconnect it |
| Session timers                                         | Died with the session; in one host they never fired at all                                                         | Due list in the hand-over; a self-ending waiter (section E); stages scheduled by the CI system                                                                            |
| Background waiters                                     | Capped by the host at about two hours                                                                              | Waiters that end on their own before the cap, re-armed first on every wake-up                                                                                             |
| Half-done manual work in a single-session client       | An agent was stopped while building data by hand                                                                   | "Stopped mid-work" section; check its notes and the environment's real state before anything else                                                                         |
| Locks                                                  | Lock files of stopped agents stayed behind                                                                         | A lock names its holder and time. Confirm the holder is gone, then clear it                                                                                               |
| Environment changes in flight                          | A change was made but its undo never ran                                                                           | Write the seed entry with its undo before the change; compare on resume                                                                                                   |
| An agent cut off by a usage limit                      | A reviewer stopped mid-review                                                                                      | Continue the same agent by message; do not restart it                                                                                                                     |

**Applying a queued write** always follows the same steps: read the live value, compare it with the expected old
value, write, read back, log. A mismatch is reported, not overwritten.

### Resuming

- **Resume from written state, not from live probes**: `PLAN.md`, `HANDOVER.md`, the memory note, then the version
  history. Run a live check only when a concrete next step needs it. An owner rejected a cluster check during a
  resume: the state was in the notes.
- **The skill file decides lanes and rules, not an old hand-over.** A resumed session once followed an outdated lane
  plan that a hand-over note still carried.
- The memory note `e2e-automation-<project>` is a pointer plus the owner's standing decisions
  (`assets/memory-note.md`). State lives in the E2E root.

## E. Unattended stretches (nights, weekends)

1. **The owner states three things first**: what is pre-approved (for example: queueing the pipeline, commits and
   pushes on one named work branch after a clean scan), which branch, and what is forbidden (for example: cloud and
   cluster commands, restarting shared services, sending results, new tickets, production). Add the goal and the
   stop condition. Write them into a delta brief (`assets/brief-unattended.md`) that every agent of the stretch
   reads.
2. **No command that could raise a permission prompt.** Nobody is there to click. A pending prompt once stopped a
   whole night without any error: the session sat idle for seven hours. List the forbidden command families in the
   brief. When unsure whether a command prompts, do not run it.
3. **The keep-alive pattern.** A long task outlives the host's limits, so the session must wake itself:
   1. Start a background waiter that polls the run and ends on its own before the host's cap (about 110 minutes
      under a two-hour cap), printing "done" or "still running". Its end re-invokes the session.
   2. **On every wake-up, start the next waiter as the very first action**, before reading any result. A night was
      lost because triage began before re-arming: the session sat idle from shortly after midnight until the
      morning.
   3. Do not rely on session timers. In one host they did not fire, and a finished rehearsal waited four hours for a
      ping from the owner.
4. **One owner file, append-only** (`assets/owner-file.md`), under `drafts/`. Everything that needs the owner, the
   test-management tool or the tracker goes there instead of being done: case-text changes, automation flags,
   tickets, decisions, owner steps. Agents append lines and never rewrite another agent's lines. The file ends with
   "Decisions needed".
5. **Usage limits: pause and resume.** Let running agents finish, start nothing new, save the resume state, continue
   after the reset. Never downgrade a lane, merge briefs or cut scope. An owner put it this way: delay rather than
   cheapen.
6. **One environment-touching agent at a time**, unless ownership of data and files is proven disjoint. A
   single-session resource (a desktop client, an admin session) has exactly one agent, named in its brief, which
   takes the lock and leaves the resource as it found it.
7. **Rules for each agent of the stretch**: work only on the cases in your brief; back up a file before editing it;
   change shared helpers additively only and say so; log a seed with its undo before making it; stop everything on
   `[SIGN-IN]` or `[GUARD]`; append one ledger entry at the end.
8. **Mind the clock.** Stay out of the shared stage's deployment window: a rehearsal started late in the evening
   lost every profile to the nightly redeployment. Check the queue before queueing a run; a duplicate was once
   queued by mistake. When the owner is back, give one report: results, what changed, the numbered decisions.

## F. Working with other people on the effort

- **A hand-off package must work from a one-line prompt.** It contains: a start file with that prompt; the split of
  work and the batches; setup; conventions; the rule for case versus product; the lessons so far; the hard rules;
  the run and fix loop by failure class; the cases; a working copy without dependencies, sessions, runs or secrets
  (scanned); the secrets file handed over separately; network access for the person; a branch and a pull request per
  batch.
- **Sharing one environment needs three things**: exclusive actors and days per person, access for the second person
  (an allow-list entry was forgotten once and blocked a case), and a change log both read. Prefer a separate
  environment.
- **Another person's green is not green until your own run confirms it.** Seven handed-back greens were run again; a
  last fix had never been run and was wrong.
- **When someone leaves**: merge their branch after a secret scan, move their backlog and lessons into your own
  files, remove the hand-off package, and drop the coordination that is now useless (announcements, the shared
  change log).
- **Budget the coordination.** In one effort a second developer worked two days on one batch and left after three.
  Coordinating a person in the loop costs a lot compared with one more agent. State that cost when the owner
  considers adding a person.

## G. Git and publishing

- **One branch per fix area per wave.** Each agent works in its own working copy and never pushes. The orchestrator
  merges and publishes. When two branches fixed the same cases, compare the overlapping test files before merging
  and port each harness fix once.
- **Never push a long-lived branch directly.** Cut a work branch from the remote base and push that; a pull request
  into the long-lived branch is fine. A direct push bypasses review and CI.
- **Chain the secret scan before every commit** (ground rule 4).
- **Never commit tool caches or symlinked folders.** Set up the ignore file on day one and do not stage
  "everything". A dependency folder that was a symlink was once committed; a later install step followed it and
  emptied the shared dependency folder. Check the status before a merge commit.
- **Do not regenerate generated lists over hand edits.** A regeneration once rewrote hand edits in the run lists and
  the cast table. Edit by hand, or make the generator merge.
- **Back up before bulk offline edits**: a copy next to each file. While a run uses the harness, refactor on a copy,
  verify there (it compiles, the number of listed tests is unchanged), and hand over a patch with a short apply
  note. Do not edit a script while it runs.
- **Watch a new pull request for about half an hour** for automated findings, handle them, then stop. Longer
  watching burns usage for nothing. Never spend paid review credits on your own.
