# Phase 3 — Test cases of record

Read this before you write or change any case text. Phase 3 and every later change to what a case says run on the
Analyst lane: a vague case produces a vague test, and a wrong case produces a red that somebody must investigate.

## Contents

1 Which standard governs · 2 The default standard · 3 What experience added on top of the standard · 4 The twin rule
for screens embedded in a companion client · 5 The suite tree · 6 Batch files: the source of truth · 7 The coverage
contract · 8 Writing to the tool safely · 9 The audit · 10 Closing the loop with the people who know the product ·
11 After Phase 3: changing a case · 12 Numbers for planning

## 1. Which standard governs

1. Ask for the organisation's test-writing guide and read it in full. **It wins over this file.**
2. If there are several guides and they conflict, list the conflicts and let the owner decide which one governs. Do
   not blend them. In one effort an older team guide demanded a layer prefix in every title and sub-suites per layer,
   and the organisation-wide guide forbade both; a blend would have broken both.
3. If there is no guide, use the default standard in section 2. Record the decision in `profile.md`: the link, or
   "default standard", plus every deviation the owner agreed.
4. Apply section 3 in every case, as far as the governing guide does not say otherwise.

## 2. The default standard

**Terms.** A _test case_ is one behaviour to verify, with steps and expected result. A _suite_ is a folder that groups
cases by functional area. A _plan_ is a reusable list of cases executed together. A _run_ is one execution of a plan,
with one result per case. A _milestone_ is a release and groups its runs. _Smoke_ is a small set of critical cases run
after each deployment; _regression_ re-tests existing functions for each release.

### Where a case goes

- Project = the application under test. Suite = functional area. Sub-suite = a screen, flow or capability.
- At most three levels: Area › Sub-area › Flow. Deeper trees hide cases.
- Organise by functional area only. Team, sprint, release and layer are fields or milestones, not suites, because they
  change while the behaviour stays.
- When unsure, place the case where the user would look for it, not where the code lives.
- One case per behaviour. Never copy a case into a second suite; classify with fields instead.
- Automated and manual cases live together in the same suite. Search it for an existing case before creating one.

### Naming

- Suite: a noun, Title Case, business language ("Expense Claims").
- Sub-suite: an action or flow, sentence case ("Approve / reject claim").
- Case title: the expected behaviour, sentence case, starting with a verb or a condition ("Approved claim appears in
  the payment list"). No technical prefix and no id (no "[E2E]", no "TC_001"): layer and ids are fields.

### Fields

| Field                  | Required    | Default | Values                                           | Meaning                                                                            |
| ---------------------- | ----------- | ------- | ------------------------------------------------ | ---------------------------------------------------------------------------------- |
| Layer                  | yes         | –       | E2E, API, Component                              | a full journey as a real user; the back end behind a screen; one piece of a screen |
| Severity               | yes         | Normal  | Blocker, Critical, Major, Normal, Minor, Trivial | impact if the function fails; technical, rarely changes                            |
| Priority               | yes         | Medium  | High, Medium, Low                                | how soon and how often to execute; business view, may change                       |
| Tested by              | yes         | QA      | QA, Business (several allowed)                   | who executes it; decides which runs include it                                     |
| Automation status      | yes         | Manual  | Manual, Automated                                | the current state                                                                  |
| To be automated        | no          | off     | checkbox                                         | a manual case planned for automation; cleared once automated                       |
| Included in regression | no          | off     | checkbox                                         | set once the feature is released                                                   |
| Milestone              | no          | empty   | a release                                        | for cases of a new feature: the release that introduces it                         |
| Requirement links      | recommended | empty   | stories, epics                                   | traceability; several allowed; never bugs                                          |

The environment is set on the run, never on the case. Where the automation framework's reporter sets layer and
automation status itself, do not change them by hand; otherwise Phase 5 sets the status with a logged write.

### Steps

- Write steps as Given / When / Then. Preconditions go into Given steps or the preconditions field.
- Use concrete, realistic data with business meaning ("Marketing", "Maria Keller"), not "test" or "xxx".
- No environment-specific ids. Fixed dates only when the date matters for the rule; otherwise relative ("next month").
- Given steps describe the state needed before the test, not data assumed to exist. Automated tests create and clean
  up their own data. When the exact value does not matter, describe the data ("a cost centre with an open budget").

```text
Given I am signed in as approver of the cost centre "Marketing"
And "Maria Keller" has a pending expense claim of 120.00 for "Train ticket"
When I approve the claim
Then the claim appears in the payment list
And the entry shows the claimant, the amount and the cost centre
```

### Plans, runs, defects, retests: what automation must fit into

- Plans are static lists: Smoke = regression cases with High priority; one regression plan per audience; plans per
  release. A new case is not added to a plan automatically. One plan can make many runs (for example one per
  supported older version); a run has exactly one plan.
- Every automated test links to a case that was created in the tool first. The pipeline reports results into the run.
  Automated and manual cases can share a run; the pipeline updates only the automated ones.
- Defects: mark the result failed, create the defect from the failed result and push it to the requirements tracker,
  which is the source of truth for defects. Look for an existing issue first.
- Retest: when the issue is resolved, re-execute the failed case in the same run, or in a retest run of only the
  failed cases under the same milestone.
- At release closure: set "included in regression" on the new feature's cases and add them to the plans.

## 3. What experience added on top of the standard

### Structure

- **Exactly one When and one Then per case.** Further outcomes of the same action are And lines. Several fields shown
  after one action are one Then with And lines, not several cases.
- **Variants of one behaviour are one outline case with an examples table**: languages, roles, weekdays, statuses,
  data combinations. Even the trigger can be a column ("When `<event>`"). Twenty near-identical cases hide the one
  that differs. When the scope changes, sweep the examples rows too: rows for a client that had left the scope
  survived in outlines after its whole cases were gone.
- **Only Given / When / Then / And / But.** The first step is a Given; no Then comes before the When.
- **Preconditions are a separate field and describe a state in business words**: "Tenant with room booking and
  approval switched on; calendar system connected". Never a technique, never an environment.
- **Data setup is a Given that states the result, not the method.** "Given Maria Keller has a confirmed booking next
  Tuesday", not "seed a booking through the interface". The automation chooses the method.
- **A Given must be possible under the product's rules.** Some cases described a state the server never shows (two
  objects on one day that the product hides by design). Check the display and validation rules when you compose a
  state from several conditions.

### Data and wording

- **People, units and objects with business meaning; roles, not logins.** Write the case in the standard's language.
- **Quote labels exactly as the screen shows them, in the screen's language, taken from the current translation or
  label files and the component that renders them.** Never from old documentation: some cases quoted a heading that
  belonged to another page and a button that had been renamed long ago.
- **Relative dates inside the range the product supports.** "Next Tuesday", "the first day of next month". Seeded data
  ages, and some dependent systems only see a few months ahead; a case dated outside that range cannot be seeded.

### Forbidden content, enforced by a scan

A case is read by product people and outlives every environment. The checker scans every text field and rejects:

- hosts, environment names and ids, tenant ids, run-specific ids, template placeholders;
- credentials and anything that looks like a hash or a token;
- script names, logins of shared test accounts, harness wording ("worker", "agent", "seed script");
- ids outside the tags. The scenario id is a tag and is named once in the description, never in a title or a step.

### Title and description

- **Title**: as in section 2 (an actor may start it); aim for at most 120 characters; no trailing period. A twin's
  title ends with "… when opened from <companion client>", so the two cases are told apart in a list.
- **Description**: one to three sentences on what the case checks, then `Scenario <id>.`, then one `Source: <page
title>` line per legacy page (no link: the scan rejects it; the row ids are in `sources`), plus a fixed phrase if
  one applies.

Fixed phrases have fixed meanings, so that people and scripts read them the same way:

| Phrase                                       | Meaning                                                                                                |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| `Known issue: <short text> (<ticket>)`       | The case states the correct behaviour and fails until the fix. This is intended.                       |
| `Recorded, not judged: <observation>`        | The product does this; nobody has decided whether it should. Later it becomes a decision or a ticket.  |
| `Retired <date> (<who>): <reason>`           | Put in front of the description when the case leaves the regression. It must also leave the run lists. |
| `Kept manual <date> (<who>): needs <reason>` | Put in front when a decision keeps the case with a human.                                              |

### Field guidance

- **Layer**: E2E; API only for a pure interface behaviour (such a case may name the endpoint path). **Behaviour**:
  Positive or Negative; it flips when a product decision turns the case around.
- **Severity**: Critical for sign-in and security, data written wrongly to a system of record, wrong amounts. Major
  for main journeys. Normal for lists, filters, screens. Minor for texts, languages, cosmetics. Blocker was not needed
  in practice; use it only as the governing standard defines it.
- **Priority**: High only for the one main happy path per area. High cases are the smoke set, and a smoke set that
  grows stops being run after each deployment. In one effort 20 of about 1,000 cases were High. The checker warns when
  an area exceeds its smoke limit. Low for rare variants; everything else Medium.
- **Manual** only for what no automation can do: a real push message on a real device, a real third-party client, an
  external system that exists only in production, and scenarios with run mode `human`. "Hard to automate" is not a
  reason. Runner `human` and automation "Manual" always go together.
- **Regression flag**: on, except for a feature that is not released yet. Those cases are written with the flag off
  and handed to the developer who completes the feature.
- **Required custom fields** (such as "Tested by") are set from the first write: the tool may reject a case without
  them, and adding them later means touching every case twice.
- **Requirement links**: collect the keys in the batch file. Prepare the link list during the audit and apply it only
  after the owner's approval. Link stories and epics, never bugs: a defect is linked from a failed result. In one
  effort more than half of the collected keys were bugs and were skipped.
- **"Automated" is never set in this phase**: a case that is not manual is `To be automated`. It becomes `Automated`
  after a confirmed green run of published code (`references/05-automation-waves.md`).

## 4. The twin rule for screens embedded in a companion client

Some screens are web pages that a companion client (the host) embeds. They can break as a page and as an embedded page.
Testing only through the host is slow and needs a scarce driver; testing only in the browser misses the hand-off.

1. Every behaviour gets a **browser case** that opens the page directly.
2. For every behaviour decide **host-dependent?** Can it break differently when the host opens the page?
   - **Yes** for the entry point, the context the host passes in, the sign-in hand-off, behaviour inside the host
     window, and what the host shows afterwards.
   - **No** for pure page logic, with a written reason.
   - **Unsure** counts as yes: a twin too many costs one case, a twin too few is a blind spot.
3. Every host-dependent behaviour gets a **twin case**, run by the companion-client driver, in the same flow folder as
   its browser case.
4. Record every decision in the batch file (`twins`), including each "no" with its reason. The checker verifies it.

Derive which screens are embedded from the code (bridge calls, entry menus), never from memory: a wrong note in one
batch brief left a whole group of screens without twins until the agent was resumed. Where a script does the host's
part of a flow today, the browser case states the result of that part as a Given and runs only the user's part; the
twin covers the flow as the host starts it. In one effort about 90 decisions gave 47 twins and 43 written reasons.

## 5. The suite tree

1. Write the tree as data (`cases/tree.json`, shape as in `assets/tree.example.json`): area → flow → the folder's id
   in the tool, `null` until the folder exists. Next to it (`cases/tree.md`), list per flow the scenario ids at home
   there. Areas are product areas in business words, flows are user journeys (naming as in the governing standard).
2. Validate the placement mechanically: every scenario still in scope is placed exactly once; merged and dropped
   scenarios are not placed; print duplicates, missing ids, extra ids and the counts.
3. Put the whole tree into **one dedicated container** in the tool. Shared projects already hold other people's
   suites; a container keeps your writes apart from theirs and makes "never touch what you did not create" checkable.
4. **STOP — show the tree to the owner. Create nothing in the tool before the approval.** Nothing you create there is
   deleted later, so a wrong folder stays for everyone to see.
5. After approval create the folders and write their ids into `cases/tree.json`.
6. If the owner wants every scenario in the tool although similar foreign cases exist, write everything inside the
   container and list the possible duplicates. Deduplicate later by decision, never by deleting.

## 6. Batch files: the source of truth

One JSON file per batch in `cases/`, one batch per functional area or part of one (not the much smaller automation
batches of Phase 5). **The file is the truth and the tool is a target**: the tool can lose an examples table or reject
a call, and only the file lets you see that and repair it. A filled example is in `assets/case-batch.example.json`.
Name any other JSON file in `cases/` with a leading `_`, or the checker reads it as a batch.

| Part             | Fields                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             | Purpose                                                                                                                                                                               |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `batch`          | name                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | names the file and the report                                                                                                                                                         |
| `cases[]`        | `key`, `scenario`, `area`, `flow`, `title`, `description`, `preconditions`, `steps`, optional `examples {columns, rows}`, `layer`, `severity`, `priority`, `tested_by` (list), `automation` (`Manual`, `To be automated`, `Automated`: status and checkbox of section 2 in one value), `runner` (`browser`, `companion`, `human`), `behavior` (`Positive`, `Negative`), `regression` (true, false), `tags`, `sources` (legacy row ids, inventory entry ids), `requirements`, `tool_id`, `suite_id`, `status` (`active`, `retired`) | one entry per case; `key` is `<scenario id>.<n>`; `tool_id` and `suite_id` are filled after the write; all but `examples`, `requirements`, `tool_id` and `suite_id` must be non-empty |
| `checks[]`       | `scenario`, `check`, `cases`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | one entry per expectation of a scenario, with the cases that verify it                                                                                                                |
| `legacy_rows[]`  | `row`, `verdict`, `cases`, `not_carried`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           | one entry per legacy row of the area: its id and verdict from the analysis, then the covering cases or one `not_carried` value (section 7)                                            |
| `twins[]`        | `scenario`, `behavior`, `host_dependent`, `reason`, `cases`                                                                                                                                                                                                                                                                                                                                                                                                                                                                        | one entry per host-dependency decision                                                                                                                                                |
| `not_written[]`  | `scenario`, `reason`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               | active scenarios of the batch that get no case, for example deferred ones (merged and dropped scenarios need no entry: the catalogue says so)                                         |
| `row_count_note` | text or null                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       | explains a row count that differs from the analysis                                                                                                                                   |

Each batch also has a report, `cases/<batch>-report.md`: counts (scenarios, cases by runner and layer, outlines,
severities, smoke cases, checks, rows by outcome, twin decisions), tool id ranges, placement exceptions, deviations
from the analysis, and **uncertain coverage**: one line per guess. Guesses are allowed; hidden guesses are not.

One writer agent per batch (`assets/brief-case-writer.md`), at most three at a time. A scenario becomes as many cases
as it has behaviours, no more. Check each filled brief against the analysis before launch: scoping words are applied
literally. What you learn mid-wave goes into the common brief at once.

## 7. The coverage contract

`scripts/check_cases.py` reads the batch files and refuses to pass until four chains hold (see its `--help`). Its
config, `cases/checker.json` (copy `assets/checker.example.json`), names the tree (`cases/tree.json`), the catalogue
(`analysis/synthesis/catalogue.json`; first give every scenario there the `batch` that owns it) and `legacy_row_counts`
(rows the analysis classified, per batch). The project's forbidden patterns and a governing standard's enum values go
there too; only links, hosts, addresses, credentials, token shapes and template placeholders are built in.

| Chain                      | What must hold                                                                                                                                                                                                                                                                                                                                                                   |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| scenario → cases           | every scenario of the batch has at least one case, or stands in `not_written` with a reason                                                                                                                                                                                                                                                                                      |
| expectation → check → case | every expectation of every scenario (each expectation line, each oracle, each corrected expectation from the analysis) is a `checks` entry that lists the cases verifying it; every case appears in at least one check. The checker counts: fewer checks than expectations is an error. Whether a check really verifies its expectation is for the writer and the audit to judge |
| legacy row → case          | every row the analysis classified appears exactly once, with covering cases or with exactly one of `OBSOLETE: <reason>`, `DUPLICATE of <row>` (that row must be covered), `OTHER SCENARIO <id>`, `DROPPED: <reason>` (its scenario was dropped or deferred by the owner); the row count equals the analysis count or `row_count_note` explains the difference                    |
| twins                      | every host-dependent decision has a companion case; every other decision has a reason and a browser case                                                                                                                                                                                                                                                                         |

On top of the chains it checks the **format** (required fields, allowed values, the step and title shape of section
3, the forbidden-content scan) and, in **written mode**, that every case has a tool id and sits in the right folder.
The writer runs it until it passes, before any write to the tool: a failing batch is not written. After the write,
with the ids saved, it runs again in written mode. A global run over all batches writes to `cases/_foreign-rows.json`
every `OTHER SCENARIO` row whose scenario has no case in any other batch.

**Rows handed over between batches.** A writer that finds rows belonging to a scenario of another batch marks them
`OTHER SCENARIO <id>`. While the other batch is still being written, pass the rows to its writer as extra checks; in
one effort one batch handed 18 rows to a neighbour this way. The audit settles every such row, also those the checker
resolved (it only sees that the scenario has a case): covered in the owning batch, added as an examples row to an
existing outline, or a new case.

**Keep the checker in step with the case lifecycle.** Its allowed values must grow with the states that later phases
introduce (automated, retired, kept manual). An outdated checker once reported two hundred errors that were not real;
a gate whose errors nobody believes has stopped gating.

## 8. Writing to the tool safely

Writes to the tool need the owner's word. Ask once, with the tree approval, for a standing OK of the form "write a
batch once its checker run passes", and record it in the profile. The writer agent writes when its brief allows it and
the probe showed that the connector works inside an agent; otherwise the main session writes once the checker passed.

1. **Probe one case of each shape first**: plain, outline, manual, API-layer. Write it, read it back, compare every
   field: title, folder, each enum, steps, examples, tags, custom fields. Tools have quirks with outlines and with
   search indexes (`references/toolchain-notes.md`). In one effort the first wave met such a quirk mid-write: a single
   outline made a whole bulk call fail, and examples tables vanished without an error.
2. **Fix the probe in place**, by id. Never create a second copy: a duplicate cannot be removed without a delete, and
   deleting is not yours to do.
3. If the tool cannot hold something as written (an examples table inside the steps, for example), adapt only the
   payload and keep the full form in the batch file, so the checker still sees it.
4. **Write the rest in bulk calls of at most about 25 cases.** After each call, write the returned ids into the batch
   file before the next call. If the session dies, the file tells you what exists.
5. **On an error or a timeout, list the target folder and create only the titles that are missing.** A blind retry is
   how duplicates are made.
6. **Never touch folders or cases you did not create, and never delete.** Report a duplicate instead.

## 9. The audit

One audit agent after all batches (`assets/brief-case-audit.md`):

1. Run the checker globally, in written mode.
2. Resolve every foreign row (section 7).
3. **Read every case back through the tool's plain listing interface, page by page.** Do not use the search index:
   right after bulk writes one index showed about 830 of 1,000 cases.
4. Compare id, folder, title and fields with the batch files. Look for duplicates per folder. Check that every
   examples table survived. Compare the totals per area. Prepare the requirement-link list (prepare only).
5. Write `cases/AUDIT.md` in plain language (template: `assets/case-audit.md`). It includes the **uncertain coverage**
   of all batch reports as one list with an owner role per line (product owner, the team of the legacy system,
   developers, QA, or "the first run"), the new suspected defects found while writing, and **actions not taken**: what
   was left undone on purpose, and any blocked action.

**STOP — present the audit: counts, what is unsure, the questions.** After the owner's OK the session may move to the
Builder lane.

## 10. Closing the loop with the people who know the product

1. With the owner's OK, publish the questions where domain experts can answer when they have time: one card per
   question with the affected case ids, the owner role, and an answer box that keeps who answered and when.
2. **Check every answer that changes an expected result against the code before you draft anything.** Experts describe
   the product as they remember it. In one effort 3 of 18 answers contradicted the code. A contradiction becomes a
   ticket (the case keeps the decided behaviour and gets a `Known issue:` line) or a question back. Mark short,
   ambiguous answers for confirmation instead of interpreting them.
3. Build a follow-up package in `drafts/` (template: `assets/followup-package.md`): the table question | answer | code
   check | proposal, case updates as exact old → new texts, ticket drafts, documentation edits, questions back.
4. **Apply only after the owner's OK, and only if the live case still equals "old".** Read the live case, compare,
   write, read back. If it differs, somebody changed it meanwhile: stop and show the difference. Log every write
   (tool, target, old → new, result) and bring the batch file in step.

## 11. After Phase 3: changing a case

Case meaning stays with the Analyst lane for good (see "Model lanes" in `SKILL.md`). A Builder who adapts the case to
make a test pass has bent the test with one more step in between.

Changes arrive in three ways: a run shows the case is wrong, unclear or impossible (a label that is not on the screen,
a state the product does not allow, a missing precondition); a product-owner decision flips a behaviour (a red is
declared "works as designed", or the reverse); a feature is retired or parked. The path is the same for all three:

1. Whoever notices queues a case doubt in `drafts/` (case id, what was seen, evidence) and drafts no new text. The
   test keeps asserting the current text. A case with a pending text change is not marked automated.
2. An Analyst agent takes the queue (`assets/brief-case-change.md`). **It first searches for sibling cases with the
   same behaviour**: rewrites made after runs produced copies of cases that already existed, and an independent
   reviewer had to catch them.
3. It checks the code, then drafts exact old → new texts in the follow-up package format. A flip also changes the
   behaviour field and, where needed, title and severity. A retirement adds the `Retired` phrase and takes the case
   out of the run lists.
4. The owner approves. Apply with the guard of section 10, update the batch file, run the checker. Only then does
   the Builder change the test.

**Before any "the application is wrong" claim becomes a ticket, a second agent re-checks it in the code.** One drafted
bug described code that did not exist; the error was in the case. And before filing from a red, read the case
description: a `Retired` phrase means there is nothing to file.

## 12. Numbers for planning

From one effort on a product with three applications and one companion client:

| What                                        | Order of magnitude                                                                                                                                                                                                    |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Features from code; legacy rows classified  | about 400; about 600 in 7 areas                                                                                                                                                                                       |
| Scenarios                                   | about 250 (190 new, the rest from earlier work)                                                                                                                                                                       |
| Cases                                       | about 1,000 in 1 container, 17 areas and about 80 flows: 88 % browser, 7 % companion, 5 % manual; 9 % API layer; a quarter are outlines                                                                               |
| Expectation → case mappings; twin decisions | about 1,400; about 90                                                                                                                                                                                                 |
| Questions                                   | about 65 at synthesis, 10 review decisions, about 50 at case level; 18 answered in 3 days                                                                                                                             |
| Suspected defects                           | about 65 at synthesis, a third of them security or privacy; 3 more while writing cases                                                                                                                                |
| Agents for Phases 1–3                       | about 26, at most 3 in parallel                                                                                                                                                                                       |
| Elapsed                                     | discovery to reviewed catalogue about 10 hours (a third of it paused); approved tree to audited cases about 3.5 hours for 8 batches in 3 waves; answers to applied follow-ups several days, mostly waiting for people |
