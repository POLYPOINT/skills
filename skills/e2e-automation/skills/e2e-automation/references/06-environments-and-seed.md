# Phase 6 — Environments and seed data as code

Read this before any seed, cast, date rule, profile, template or clone work. Phase 6 runs on the Builder lane.
It starts with the first seed of the pilot and runs alongside Phase 5. Its files live in `seed-catalogue/`.
The orchestrator owns the catalogue, the step manifest and the profiles. Seeders (`assets/brief-seeder.md`)
write and run seed scripts. One Builder agent at a time changes the provisioning entry point or the
template hook. A Simplify pass follows every seed redesign.

## Contents

1. Why this phase exists
2. The evolution to expect
3. Working with the environment provisioner
4. The seed catalogue
5. One provisioning entry point
6. Profiles
7. Own base persons and casts
8. Realistic shapes
9. Date rules
10. Template and clones
11. Teardown and residue
12. Guards specific to environments
13. Checks before the phase counts as done

## 1. Why this phase exists

In the early pipeline runs of one effort, about 80 % of the non-passing cases were caused by seed data (126 of
156 in one profile), not by the product and not by the tests. Until the data is right, a red says nothing
about the product. A shared, long-lived environment is fine for writing tests, but it cannot give trustworthy
regression runs: data drifts as other work touches the same users, seeded dates expire, parallel runs collide.

The target is fixed from the start: **one fresh environment per profile and run, seeded at creation, destroyed
at the end, with no environment change by an agent or a human at run time.** Fresh environments need no
hygiene undo; only an undo that a later case of the same run depends on remains.

## 2. The evolution to expect

Efforts move through these steps. You may enter at any step, but aim at the end state from the first seed on.

| Step                                       | What it is                                                             | Why it is taken                                                                                              |
| ------------------------------------------ | ---------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| 1. One shared environment                  | Seeded by hand and by agents, used by every batch                      | Fastest start. Costs: contention for users, drift, residue, an undo list per batch, a time-to-live to extend |
| 2. Seed catalogue                          | One entry for every seed ever done                                     | Without it nobody can rebuild the environment, and nothing can be pre-seeded                                 |
| 3. Profiles                                | Cases grouped by the global settings they need                         | A setting switched at run time breaks every case running meanwhile                                           |
| 4. Provisioning script with a gap register | One entry point runs every scripted seed and names the unscripted ones | Otherwise a human approves dozens of manual steps per run (about 130 per run in one effort)                  |
| 5. Template + per-run clones               | A pre-seeded image built on a schedule, cloned per profile and run     | A full build took 1–1.5 hours plus repairs; a clone took a quarter to three quarters of an hour              |
| 6. Own base persons and a cast per case    | Persons you create, one dedicated copy set per case                    | The provisioner's generated persons change between versions; shared users drift                              |

Aiming at the end state means five habits that cost nothing early and are expensive to add late: record
every seed the day it is first done (section 4); write every date as a rule relative to the run day (section
9); let tests read identities and ids through the facts file, never as literals (reference 04); give every
shared-stage object a name that carries the environment or run id (section 11); mark every row a seed creates.

## 3. Working with the environment provisioner

Follow this order. Each step exists because skipping it cost hours.

1. **Get access once per machine.** A human signs in once in a visible browser; the helper stores the session
   in a file only the user can read. The pipeline uses a service identity. Do not read that identity's secret
   on your own initiative: it often has rights beyond test environments.
2. **Discover before you create.** List the available versions and builds, the expected duration per state,
   your quota and the environments that already exist. A create that fails on quota late costs the whole build.
3. **Choose one id, once.** It is often also a tenant id, a host label and a mail domain. Check the length
   limit of every system that will carry it (an id was once too long for a database column of one service),
   and make the pattern your guards accept (section 12) agree with the provisioner's limit.
4. **Create and wait with real time budgets.** Poll, and print state, retry count and last error each time.
   Bound every wait inside the script: a helper that can hang must end itself, on every platform it runs on.
5. **Right after "ready":** switch off automatic stop while you work (a stop can change the address and ends
   interactive sessions), and write one-time credential reveals into the secrets file.
6. **Never trust "ready".** Run the readiness checks below before any seed.
7. **Repair with one idempotent script** that has a read-only check mode and exit codes naming the failed
   step. Every new environment tends to have the same defects (dead services, a missing row or rule set).
   These repairs are the first seed group in the catalogue. Report each one upstream as a provisioner defect.
8. **Before parking on a human for a privileged step, check whether the environment's own credentials can do
   it.** 64 minutes were once lost waiting for an absent owner for a step that turned out to be scriptable.

| Readiness check                                      | Why "ready" is not enough                                              |
| ---------------------------------------------------- | ---------------------------------------------------------------------- |
| Every expected service is registered                 | A service missing from the registry is not reported as failed          |
| Every health endpoint answers up                     | A process can run without serving                                      |
| Every job is running **and** passes its health check | A crash loop still shows "running"                                     |
| The application reports the expected version         | A build can deploy an older artifact without error                     |
| Message and change-event queues drain                | A missing lock row once held 1,400 messages for a week                 |
| Database objects are complete (triggers, rule sets)  | 46 of 48 triggers were once missing; the reds looked like product bugs |
| The companion client starts, if any case needs it    | It is installed last and fails silently                                |

**Time-to-live and extensions.** Ask the owner before each extension (an unrequested one was once rejected).
Record the expiry and the hard cap in `HANDOVER.md` and plan the decision date as a due item: losing a
long-lived environment costs a full reseed and new ids in every facts file. An extension or a restart can
itself cause short failures (a name-resolution gap, a firewall reapplied), so expect a false sign-in alarm
right after one.

**Sharing, destroying, cost.** One owner holds the owner-only calls; each person captures their own session
and credential reveals. A refresh of the address allow-list on a shared environment must add to the list,
never replace it, or the other users lose access. Destroy only on the owner's word and by id (ground rule 8);
the only exception is the clones a pipeline owns (section 11). An environment-day costs money (single-digit
currency units in one effort) and counts against a quota per owner, so destroy an environment as soon as no
later stage needs it. Never work around the provisioner's interface (its cluster, its secret store).

## 4. The seed catalogue

The catalogue records everything that makes an environment testable. Write the entry the day the seed is
first done, even if it was done by hand. An entry (`assets/seed-entry.md`) holds: date and who, the cases
that need it, the layer, the script or `GAP: done by hand` with the exact manual steps, the undo, the
conflicts, and the lifetime: `static` (same for every run), `per run`, or `order-only` (an undo that a later
case of the same run needs).

Layers: (a) the system's own database; (b) actions only possible in a companion client; (c) identities in
the identity provider; (d) shared-stage records such as tenant registration, client records and admin
accounts; (e) feature flags and settings; (f) external systems such as mailboxes and third-party accounts;
(g) time-dependent data: whatever must exist "today", or that a scheduled job creates or removes.

Build the first catalogue by extracting every `SEED` file of every batch, then merging duplicates. In one
effort 483 raw rows became 154 items plus 16 time mechanisms, and 48 of them had no script.

**Rules for every seed script**

1. **Number scripts by layer and order** (for example 10 repairs, 20 definitions, 30 flags and secrets, 40
   cast generators, 50 shared-stage calls, 60 per-case seeds), with an undo twin where ordering needs one.
   The number makes the run order readable without opening the manifest.
2. **Idempotent.** Read the current state, write only the difference. A resumed run executes steps twice.
3. **Self-identifying.** Mark every row the seed creates (an owner marker or a name prefix). The undo deletes
   only marked rows and refuses "undo all", so it can never remove someone else's data.
4. **Read back after every write** and fail when the read differs. A write that reports success and changed
   nothing is the most expensive kind of seed bug.
5. **Emit fact lines** (`FACT|<key>|<value>`) for every id, login and day the seed fixes. A generator collects
   them into the facts file, so facts cannot go stale against the seed.
6. **Mint tokens per step.** A token minted once at the start had expired for the later steps (it lived
   about a minute), and some fifty steps failed with an authorisation error.

**Direct database writes bypass the product.** They fire no change events and refresh no caches.

- Enqueue the matching change event, or call the product's refresh, after every direct write. Make "refresh,
  then read check" a named step, so a stale cache shows up as `[ENV]` and not as a product red.
- Clear the identity provider's user cache (or restart it) after role changes, move stored sessions aside,
  and sign in fresh. A role changed in the database stays invisible otherwise.
- **Verify each seed from both sides**: in the layer you wrote to, and through the application as the actor
  the case uses. The tests check the same way and fail with `[ENV]` otherwise.
- Know which product paths create only partial rows. A day created through one interface once lacked the
  detail rows that a later flow needed.

**Dry checks before applying.** Generate into a scratch folder and compile-check. Compare a row written by
script with one created through the user interface. Check that every reference in the facts resolves to a
seed, that chain order holds, that the resolved days are the expected weekdays and no public holidays, and
that every seed script is called by a manifest step (a generator for free days once existed, never wired in).

## 5. One provisioning entry point

One command provisions an environment from nothing. No manual step hides inside a script.

- **Step manifest** (`assets/provision-steps.example.tsv`), one row per step: id, kind (script, call, wait,
  check, gap), where it runs (`template`, `clone-env`, `clone-stage`, `local`), which profiles run it, the
  script, the steps it follows, a time budget, and the gap id if it has no script. Where a step runs is data
  in this file, not code, so moving a step into the template is a one-word change.
- **State file** per environment: each finished step with time and result. **Resume** continues after it.
- **Dry run by default.** Applying needs an explicit flag, so a mistyped call cannot change an environment.
- **Explicit gap stops.** A step without a script stops the run with its own exit code and prints the manual
  steps, instead of pretending to have run.
- **Skip-gaps mode** for the pipeline: the gap is recorded, the cases it blocks are written to a list, and
  the runner leaves those cases out and reports them as skipped with the gap id. Nobody waits for a human,
  and nothing runs against missing data.

Keep the **gap register** (`assets/gap-register.md`) next to the manifest: per gap, what is done by hand, why
there is no script, the cases blocked, and what would close it (a script, a product interface, an owner
decision). The number of blocked cases gives the order in which to close gaps.

## 6. Profiles

A profile is a set of fixed global settings plus the cases that need exactly that set (`assets/env-profiles.md`).

1. For each case, list the tenant-wide and stage-wide settings it needs (flags, modes, product version). A
   tenant is one environment's own partition of a shared stage: a tenant-wide setting changes that environment
   only, a stage-wide one changes it for everyone on the stage.
2. Group cases with identical needs. Expect one large base profile: in one effort 829 of 917 cases fitted the
   base profile, and 816 of them needed nothing else.
3. Provision one environment per profile and run. Split a large profile over several environments only to
   shorten the wall-clock time.
4. A setting that a test switches and restores itself stays in its profile, but runs in an **exclusive tail**
   or a **flag window**: open, wait until caches have the value, run only the cases of that window, close,
   read back. This later replaced several small variant profiles (fewer clones, same coverage). A flag window
   may set only keys the client really loads; add a check that refuses others, because a flag set under the
   wrong group was never read and its case failed for nothing.
5. **Version-specific cases run only on a matching build.** The pipeline takes the product version as one
   parameter for the whole run; a case that needs another version is skipped with the exact need. Never fake
   an older version with a stub: the result would say nothing about that version.

## 7. Own base persons and casts

The persons a provisioner generates change between its versions: some disappear, some are renamed, special
characters are folded. In one effort two thousand lines in four hundred files named such an identity and had
to be remapped. Shared users also drift: other batches leave notifications, memberships and requests on them,
so a case can never assert "nothing exists" for a shared user.

1. **Create named base persons yourself**, about twenty, one per role archetype the cases need. Use the
   provisioner's own seed only for what you cannot create, such as the environment's first admin.
2. **Give each case a cast**: a dedicated copy set of the base persons it needs. Cases that must share state
   (a chain, a request and its approval) share one cast group. One effort ended with 839 groups: 815 for a
   single case and 24 shared.
3. **Name every cast identity by group and role**, for example `<prefix>-<group>-<role>`, so a log line or a
   leftover names its case.
4. **Keep the cast as a manifest** (`assets/cast.example.tsv`) and generate the persons from it.
5. **Run an offline check as a gate**: every actor a case declares exists in the cast, every case in a run
   list has a cast group, and no two groups share an identity.
6. **Pre-sign-in every cast identity during provisioning**, after the identity caches are cleared, except
   identities whose case tests the first sign-in. Tutorials, consent dialogs and sign-in latency then stay
   out of the timed run. Budget it: serial pre-sign-in took about 2.4 minutes per group, so 300 groups needed
   four at a time. One password submission per identity, as everywhere (ground rule 3).

**Traps of copying persons**

| Trap                                            | What happened                                                                                                                                                          | Rule                                                                                                                   |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Copies keep references to the original          | Identity subject and internal ids in 91 case facts still pointed to the base person. Most reds of the first real run came from this, and 7 cases passed by coincidence | Rewrite every reference per copy; generate facts from the copy; after such a finding, audit the greens of that run too |
| Copies inherit the original's schedule          | Days that had to be free were busy: about 75 reds                                                                                                                      | Generate the free days explicitly after copying, as a manifest step                                                    |
| Copies inherit the original's rights and groups | Every copy could act on every unit                                                                                                                                     | Scope rights per cast group (section 8)                                                                                |
| Copies multiply what the product iterates over  | 109 copies in one unit were all real candidates for one request; one pool of 169 members timed out on creation                                                         | Put each cast group in its own unit; keep pools small                                                                  |

## 8. Realistic shapes

**Seed freely, and seed properly.** Test data is cheap. When a data problem has an isolated fix that needs
more data (more persons, an own unit, extra calendar rows) and a cheaper test-side workaround (filtering,
partial isolation, skipping), take the isolated fix. Size is never an argument against a seed. The limit is
elsewhere: never fake a date and never weaken an assertion to make data fit.

Shape the data like a real installation, only more of it: **many small groups in separate units** (less work
per request and per page, and cases run in parallel), **small pools**, one per group that needs one, and
**narrow permission scopes** (a manager manages one unit, an approver approves one unit).

The story behind this: a seed gave every generated user rights on every unit. One lookup in the product then
looped over more than a thousand users on every call, passed its half-minute limit and timed out. Dozens of
cases failed on that timeout and looked flaky. Two extra parallel lanes were tried first and made it worse
(36 timeouts became 47). Real installations have a few dozen such users at most: the data was unrealistic.
Slowness that remains with realistic data goes to the optimisation backlog (ground rule 10).

## 9. Date rules

No calendar date appears in a test, a facts file or a seed script. Every day is a rule relative to the run
day `D`, resolved at run time. Cheat sheet: `assets/date-rules.md`. Reference resolver:
`scripts/date_rules.py`. Use one parser for tests, preflight and seed tools, so they cannot disagree. Its
check mode resolves a rule file for every run day of a span, which finds rules that break only on some days.

| Rule                 | Meaning                                                                                              | Kind             |
| -------------------- | ---------------------------------------------------------------------------------------------------- | ---------------- |
| `D±n`                | The run day plus or minus n days                                                                     | today-relative   |
| `W±n`, `W±n.tue`     | The Monday of the run day's week plus or minus n weeks; with a suffix, that weekday of the same week | weekday-relative |
| `M±n.dd`, `M±n.last` | Day `dd`, or the last day, of the month n months from the run day's month                            | month-relative   |

**Keep the three kinds apart.** A weekday-relative day keeps its weekday whatever the run day is: seeded
calendar data is laid out this way, anchored on the Monday of the run day's week. A today-relative day
("yesterday", "the run day", "tomorrow" for a second phase) changes its weekday with the run day. A
month-relative day serves month totals and month views. When the kinds are mixed, moving the run day turns a
future day into a past one, or pushes a day out of the product's write window.

**A run must work on any weekday.** One effort pinned the run day to one weekday. The first run started on
another day died in preflight, and 644 rules had to be classified and converted (521 weekday, 29 today, 94
month). A case whose intent cannot hold on some weekday is not bent: it ends `[ENV] calendar: <reason>` on
those days until the owner decides (root-cause tag `RUN-DAY`).

**Resolve lazily, per case.** With an eager loader, one rule (day 31 of next month) would have stopped every
case on 44 of 104 planned run days.

**Run-day hook.** Data that must exist "today", or inside a short write window counted from the run day, is
created by a per-case hook on the run day. It cannot live in a template built days earlier.

**Encode the product's own limits as assertions in the date helper.** Typical ones: writes on past days are
accepted only a few days back; changes are published only for today plus some months; later months stay
hidden until a separate step releases them. The helper throws `[ENV] calendar: …` when a resolved day falls outside, and
`DATA-NEEDS` names the limit.

**Calendar traps to check on every run**

- Month ends ("seven days back" lands in the previous month early in the month); months with fewer days.
- Public holidays on seeded days; weekends ("tomorrow" is a Sunday, "today" is not a working day).
- Week labels that cross the year end carry the year of their last day.
- Midnight and time zone: compute `D` in the product's time zone; recompute when a run crosses midnight.
- Scheduled jobs that create, clear or change data at fixed hours.

**Clones of an older template.** The template's calendar is anchored on one Monday. A clone is valid only
when the run day's week and that anchor are a whole number of weeks apart and every seeded date is shifted by
exactly those weeks; then weekdays stay. Prove the calendar start after every build (read the first seeded
day back), reject a revision whose proof fails, and refuse a build that crosses midnight. In the source
effort the shift was designed, then postponed: a run on another day rebuilt the template anchored on that
day. Mark a shift `NEEDS EVIDENCE`: month-keyed rows, derived totals and caches do not simply move.

## 10. Template and clones

Decide per step where it runs, and write it into the manifest.

| Where         | What belongs there                                                                                                                           |
| ------------- | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `template`    | Everything identical for every run: repairs, definitions, base persons, casts with their calendars and rights, static flags                  |
| `clone-env`   | Whatever depends on the clone's own id: rewriting the builder's id, per-clone identifiers, cache clears                                      |
| `clone-stage` | Objects outside the environment: tenant registration, identities, the sign-in domain, client records, the per-run admin account, pre-sign-in |
| `local`       | Facts generation, the run-day hook, preflight                                                                                                |

**Build hook.** Ask the provisioner for a hook that pauses the build before the image is sealed, lets your
pipeline run the seed bundle on the builder, and takes one exit code back. Your pipeline must report on every
path (success, failure, timeout, cancel); otherwise the builder waits for its own timeout, and a failed
revision plus a builder environment stay behind. Clean both on failure and never retry a builder in place.
Before sealing, wait until the services are up again after any restart, and empty the change-event queues or
assert that they are empty: queued events are otherwise baked into every clone.

**Rebuild schedule and triggers.** Rebuild on a schedule (weekly, the evening before the run day) and when
any of these changed: the age limit is passed, the product version, the provisioner's seed version, the hash
of your own seed bundle. Allow one automatic rebuild after a failed build; a build costs about two hours, so
after a second failure skip the run and fix in daylight. Simulate the cadence rule offline before scheduling
it: a daily check for "older than six days" once reused the template every other week.

**After any seed change, force a rebuild before the next run.** A reuse check that cannot see your bundle
silently runs the old data, and every fix looks ineffective. Record the bundle's commit in the revision, let
the validate stage compare it with the pinned revision of the test repository, and prefer revisions whose
build hook reported success. Write next to every seed fix where it takes effect (next run, next clone, next
template build): see `references/08-triage-and-speed.md`.

**Clones share everything in the image, including identifiers you assumed unique.** In one effort every clone
kept the builder's mail domain. The identity provider routes a sign-in by domain, and one domain maps to one
tenant: the clone seeded last took the domain, and every other profile's users signed in to that clone. 124
cases went red at once and some passed by coincidence. It stayed unseen until the first run with several
profiles. Two rules follow:

- **Per-clone identifiers.** Every identifier another system routes or looks up by (sign-in domain, client
  id, a second tenant's name) carries the clone id, set in a `clone-env` or `clone-stage` step.
- **A guard after every sign-in** that the session belongs to this clone: the tenant in the session must
  equal the environment id, else `[ENV] wrong tenant` for that case. Log one line when the guard cannot find
  the claim, so an inactive guard is visible. The guard's code belongs to the harness (reference 04).

## 11. Teardown and residue

1. **Teardown always runs**: after success, failure and cancel. A generous time-to-live is only a safety net.
2. Order: **shared-stage cleanup per environment first, then destroy, then poll until the environment is
   gone.** After the destroy, the ids that cleanup needs can no longer be read.
3. **The pipeline's identity owns the clones.** In many provisioners only the owner can delete, so a person
   cannot clear what a cancelled run left. The first stage of the next run sweeps that identity's orphans,
   keeping the environments of runs that are queued, running or deliberately kept. List a kept environment
   in `HANDOVER.md` with its expiry and who must destroy it.
4. **Run-unique names on every shared-stage object** (users, client records, admin accounts, configuration
   versions), so cleanup can find them by pattern.
5. **List what deleting an environment does not remove**, and delete each kind explicitly. Typical: identity
   users, client records, admin accounts, mock settings, database rows of the tenant.
6. **Read back after cleanup** and report counts. A cleanup step that could not reach its target (a blocked
   route, an expired token) fails loudly, and the environment ids it missed go to the hand-over.

Residue from cancelled runs accumulates and causes later failures that look unrelated: a registry screen that
loads only the first hundred entries hid new entries once 157 leftovers had piled up; a domain left mapped to
a dead environment made the identity provider show a chooser that no test expected. Leftovers inside one
long-lived environment are covered in `references/05-automation-waves.md`.

## 12. Guards specific to environments

Harness guards and the sign-in marker are in `references/04-harness-and-pilot.md`. Three more belong here:

- **Environment-name pattern.** Every script that writes to a shared stage accepts only environment ids
  matching the test pattern (prefix, allowed characters, maximum length) and refuses anything else.
- **Sweeps have an offline mode** that reads only the local ledger, and agents use only that mode. A live
  sweep by an agent once made calls on a stage while someone else's session was active.
- **No tests or teardown across the shared stage's own deployment window.** Sign-ins and cleanup fail while
  services restart (`references/07-pipeline.md`).

## 13. Checks before the phase counts as done

- A fresh environment becomes runnable through the one entry point; the only hand steps are registered gaps.
- Every seed has a catalogue entry and every script a manifest step; cast, facts and date checks pass offline.
- A run on a weekday other than the usual one passes preflight.
- Two clones of one template ran in parallel and every session stayed in its own clone.
- A cancelled run left nothing behind after the next run's sweep.
- A Simplify pass ran after any seed redesign (SKILL.md, model lanes).
