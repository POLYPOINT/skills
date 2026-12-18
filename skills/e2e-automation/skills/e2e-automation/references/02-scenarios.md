# Phase 2 — Scenario catalogue

Read this when Phase 2 starts and when you brief an area agent, the synthesis agent or the reviewer.
Phase 2 runs on the Analyst lane.

## Contents

- Purpose and outputs
- Area agents: one per functional area
- The verdict vocabulary
- What a scenario contains
- Synthesis
- The independent review
- Security findings
- The checkpoint
- Traps

## Purpose and outputs

Phase 2 reconciles what people test by hand (inventory A) with what the product does today (inventory
B) and turns the result into scenarios: fewer and sharper than the manual click lists, each with an
expectation that a machine can check.

| Step               | Who                | Output                   |
| ------------------ | ------------------ | ------------------------ |
| Area analysis      | one agent per area | `analysis/areas/<area>/` |
| Synthesis          | one agent          | `analysis/synthesis/`    |
| Independent review | one fresh agent    | `analysis/review/`       |

## Area agents: one per functional area

Use one template brief for all areas (`assets/brief-area-analysis.md`) and fill in only what differs:
the pages of the area, the inventory entries that belong to it, the scenario-id prefix, and notes. One
template keeps the outputs comparable, which the synthesis and the coverage contract of Phase 3 depend on.

Each area agent produces eight outputs, in this order:

| #   | Output                    | File                             | Content                                                                                      |
| --- | ------------------------- | -------------------------------- | -------------------------------------------------------------------------------------------- |
| 1   | Exports                   | `pages/`                         | every page of the area, plus child pages that hold the steps, if Phase 1 did not export them |
| 2   | Legacy-row inventory      | `rows.md`                        | one row per test step or check found on the pages, id `<source id>#<n>`                      |
| 3   | Verdicts                  | `analysis.md`                    | each row judged against today's code, with evidence                                          |
| 4   | Documentation corrections | `doc-corrections.md`             | concrete edits per page, as proposals                                                        |
| 5   | Gaps                      | `gaps.md`                        | features no row touches, with risk and a recommendation                                      |
| 6   | Scenario catalogue        | `scenarios.md`, `scenarios.json` | the scenarios and their JSON records                                                         |
| 7   | Data plan                 | `data-plan.md`                   | who and what each scenario needs, with concurrency notes                                     |
| 8   | Manual-only scenarios     | `manual-only.md`                 | what no automation can do, with the reason and a substitute                                  |

Notes on the outputs:

- **Rows (2).** A row is the smallest thing a tester checks: one step with its expected result. Columns:
  id, title, steps (short), expected, roles or users, environment named, prerequisites. The id
  `<source id>#<n>` is stable from here on: Phase 3 proves row by row that nothing was lost, so a row
  that is renumbered later breaks that proof.
- **Verdicts (3).** Lead with the verdict counts, then the key facts from the code (numbered, cited),
  then per page: row → verdict: reason (evidence) → scenario id. The file ends with two lists that the
  synthesis collects: the area's suspected defects and its open questions, each with a local id.
- **Corrections (4).** The agent writes "replace X by Y" per page and step. It never edits the
  documentation: that is a write outside the machine, and the page owner must agree (template:
  `assets/doc-corrections.md`).
- **Gaps (5).** Columns: gap id, feature ids, what is untested, risk and why, recommendation. The
  recommendation says **E2E or lower-level test**. A pure calculation or validation rule is cheaper and
  more stable as a unit or integration test; recommend E2E only where the behaviour needs the deployed
  system, several applications, or a real user journey.
- **Data plan (7).** For each scenario: the actors by role, the objects it owns (and the dates, where
  data is dated), and whether it changes state that other scenarios see. Two scenarios that write to
  the same record, or one that flips a setting for the whole tenant, cannot run side by side; saying
  so here is what later allows parallel runs.
- **Manual-only (8).** The scenario stays in `scenarios.md` with run mode `human`. Here, give the reason
  no automation can do it (a real push message on a real phone, a real third-party client), and name
  the closest automatable substitute, for example "assert the outgoing message at the interface".

### Prioritise by the core regression set

When an area is too large for one agent's budget, the brief says: cover the core regression set first,
then the high-risk gaps, then the rest. The agent lists what it did not reach instead of thinning every
scenario. An area that is too large is better split in two than rushed.

## The verdict vocabulary

Every legacy row gets exactly one verdict against the code at the recorded commit.

| Verdict        | Meaning                                               | What must be written with it                                             |
| -------------- | ----------------------------------------------------- | ------------------------------------------------------------------------ |
| `CURRENT`      | the row still describes the product                   | the scenario it maps to                                                  |
| `OUTDATED`     | the feature exists but steps or expectation changed   | what changed, with evidence, and the corrected steps and expectation     |
| `OBSOLETE`     | the feature or path no longer exists                  | the evidence (removed code, switched-off flag, replaced flow)            |
| `UNVERIFIABLE` | the code in reach does not show whether the row holds | what is not visible and who could tell; the nearest checkable substitute |
| `DUPLICATE`    | the same check as another row                         | the row it duplicates                                                    |
| `OTHER-AREA`   | the row belongs to another functional area            | the area, and the scenario there if known                                |

**Every row maps to a scenario or is dropped with a reason.** There is no third state. A row without
either is the usual way coverage shrinks unnoticed. `UNVERIFIABLE` rows are not dropped: they map to a
scenario and raise an open question. Evidence is a page id, a file and line, or a commit; a verdict
without evidence is a guess and is marked as one.

For orientation: in one area of 165 rows the verdicts were 57 current, 24 outdated, 24 obsolete, 14
unverifiable, 34 duplicate and 12 for other areas. Expect only about a third of the legacy rows to be
right as written.

## What a scenario contains

Template: `assets/scenario.md`. A scenario is a block of text plus a JSON record. (The word "twin" is
kept for Phase 3, where it means the companion-client copy of a browser case.)

| Part              | Content                                                                                  |
| ----------------- | ---------------------------------------------------------------------------------------- |
| Id and title      | `<PREFIX>-<nn>` and the behaviour in one line                                            |
| Data prerequisite | the state that must exist before the scenario starts, in business words                  |
| Preconditions     | settings, rights, language, connected systems                                            |
| Steps             | what the actor does, numbered, including what to capture                                 |
| Expectations      | what must be true afterwards, each one separately checkable                              |
| Oracle            | where exactly the truth is read: a response field, a listing, a record in another system |
| Evidence          | the files to keep: screenshots, captured responses                                       |
| Sources           | legacy row ids and inventory entry ids with file and line                                |

**The oracle must be concrete.** "The booking is shown correctly" cannot fail in a useful way. "The
day listing returns exactly one booking, owned by the other member" can. If you cannot name the oracle,
you have not understood the behaviour yet, or it belongs in the manual-only list. Each expectation
later becomes a line of the coverage contract, so write expectations one fact at a time.

The JSON record holds what planning needs and what a person should not have to parse from prose:

| Field                          | Meaning                                                                                                                |
| ------------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `id`, `area`, `title`, `roles` | as in the text block                                                                                                   |
| `run_mode`                     | `automated`, `human` or `dropped`                                                                                      |
| `runner`                       | `browser`, `companion` or `human`                                                                                      |
| `env`                          | what the scenario needs: a throw-away environment, the real legacy system, a shared stage, external systems            |
| `setting_mutation`             | the tenant-wide or global setting it changes, or null                                                                  |
| `data_needs`                   | the data prerequisite in one line                                                                                      |
| `actors`                       | how many distinct persons take part                                                                                    |
| `exclusive`                    | true if it cannot run while others run on the same environment                                                         |
| `est_minutes`                  | rough effort to execute once                                                                                           |
| `depends_on`                   | scenarios whose result it needs                                                                                        |
| `sources`                      | legacy row ids and inventory entry ids                                                                                 |
| `expectations`                 | the facts of the Expect line, one string each; the coverage checker of Phase 3 counts them                             |
| `merged_into`                  | set by the synthesis when a scenario is absorbed by another                                                            |
| `status`                       | set by the synthesis: `merged` when `merged_into` is set, `dropped` when the run mode is `dropped`, otherwise `active` |

Example (an invented room-booking application):

```text
### BKG-02 Booking a room that is already taken is rejected (two languages)
> Data prerequisite: room "Meeting room 2" has a confirmed booking by another member, tomorrow 10:00–11:00.
> Pre: the member may book rooms of this site; interface language English.
> Steps: 1. As the member, open the room calendar for tomorrow and request "Meeting room 2", 10:30–11:30.
>   2. Capture the response to the create call and the message shown. 3. Switch the profile language to
>   French and repeat. 4. Restore English.
> Expect: the create call is refused with error code `BOOKING_CONFLICT`; the message shows the translated
>   conflict text in both languages (no raw message key); no second booking exists afterwards.
> Oracle: `errorCode` in the response body; the day listing of the room returns exactly one booking,
>   owned by the other member.
> Evidence: message-en.png, message-fr.png, create-response.json, day-listing.json.
> Source: <legacy page id>#19; ROOMS-BOOK-03 (`<file>:<lines>`).
```

```json
{
  "id": "BKG-02",
  "area": "booking",
  "title": "Booking a room that is already taken is rejected (two languages)",
  "roles": ["member"],
  "run_mode": "automated",
  "runner": "browser",
  "env": { "throwaway_environment": true, "real_integration": false, "shared_stage": null, "external": [] },
  "setting_mutation": null,
  "data_needs": "one confirmed booking by another member, tomorrow",
  "actors": 2,
  "exclusive": false,
  "est_minutes": 10,
  "depends_on": [],
  "sources": ["<legacy page id>#19", "ROOMS-BOOK-03"],
  "expectations": [
    "The create call is refused with the error code BOOKING_CONFLICT",
    "The message shows the translated conflict text in both languages, no raw message key",
    "No second booking exists afterwards"
  ],
  "merged_into": null
}
```

Rules for scenarios:

- **Never design a scenario that triggers a stage hazard** from `analysis/inventory/automation/stage-hazards.md`:
  no wipe or reset endpoint, no real message to a real-looking address, no stage-wide switch outside an
  agreed window. A scenario is copied into cases and tests many times; a hazard written here is executed.
- **A suspected defect does not bend the expectation.** The scenario states the correct behaviour, and
  the suspicion goes to the register with this scenario as the one that will confirm or clear it.
- **Fewer and sharper.** Merge click lists that check one behaviour; split a list that checks three. In
  one effort about 590 legacy rows became about 190 scenarios.

## Synthesis

One agent (`assets/brief-synthesis.md`) merges the area outputs into four results in `analysis/synthesis/`.

1. **One catalogue with stable ids** (`catalogue.json`, `catalogue.md`). Keep every area id. When two
   areas describe the same scenario, set `merged_into` on one of them; never renumber, because rows,
   gaps and questions already cite the ids. Confirm every scenario's run mode: `automated`, `human`
   (kept, executed by a person) or `dropped` (with the reason). `catalogue.json` is one JSON list of
   all scenario records, each with its `status`: this is the file the coverage checker of Phase 3 reads.
2. **One deduplicated list of open questions** (`open-questions.md`, template `assets/open-questions.md`).
   Each question has who raised it, a **recommended default** and a **blocks** column. The default lets
   work start today; the blocks column names what stays blocked until a person answers. A section at
   the end records the decisions taken, with who and when, so nobody asks twice.
3. **One register of suspected defects** (`suspected-defects.md`, template `assets/suspected-defects.md`).
   Each entry has a type, a severity, where it came from, evidence at file level, and **the scenario
   that will confirm or clear it**. A suspicion from reading code is a hypothesis: in practice some were
   confirmed by a run, and some did not reproduce. The register ends with a **"Not defects"** section
   for alarms that were checked and cleared, so the same false alarm is not filed twice.
4. **Documentation corrections stay proposals** (`doc-corrections.md` indexes the area files). Each page
   gets an owner and a target date. Without an owner they stay proposals forever; and if the automation
   slips, corrected manual pages are the one lasting result of the analysis.

At the head of `catalogue.md` the synthesis also reports the totals per area (rows by verdict, gaps
by risk, scenarios by run mode), every `OTHER-AREA` row with the scenario it landed in, and every place
where two areas disagree about the same feature. A row handed to another area has no home until
someone checks that it arrived.

## The independent review

Before the owner sees the catalogue, one reviewer judges the whole package against the code and the
legacy pages (`assets/brief-independent-review.md`).

**Who.** A fresh agent on the Analyst lane that took no part in Phases 1 and 2. Give it the material
(plan, inventories, exports, area folders, synthesis) and the questions below. Do not give it your
summary, your doubts or your conclusions: an agent that is handed a conclusion tends to confirm it.

**Its fixed questions.**

| Question                      | What it checks                                                                                                             |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Completeness against practice | Does the catalogue cover what is really executed today (core set, round records)? Is every narrowing an explicit decision? |
| Correctness against the code  | Re-derive a sample of verdicts and of expectations from the code, from scratch                                             |
| Executability                 | Can each scenario be run as written: data obtainable, oracle reachable, steps unambiguous?                                 |
| Environment safety            | Can any scenario trigger a stage hazard, or harm another user of a shared stage?                                           |
| Security                      | Are the security suspicions sound, and is anything in the plan itself unsafe (secrets, real addresses)?                    |

**Minimums.** Set them in the brief, for example at least 15 verdicts and 15 expectations re-derived,
and at least three legacy pages sampled per area. A review without a minimum tends to read the
summaries and agree.

**What it returns** (in `analysis/review/findings.md`):

- a **spot-check ledger**: what was checked, where in the code, result;
- **ranked findings** (blocker, major, minor, nit), each with a concrete fix, not only a complaint;
- a **numbered decision list for the owner**: each item a question with options and a recommendation.

What such a review caught in one effort, with 41 spot-checks and no wrong verdict among them:

- A blocker: a sign-in scenario could have sent a real one-time code to a seeded, real-looking address,
  because that message type was not gated by the tenant's send switch.
- A silent narrowing of today's coverage: the manual practice tested several supported versions of a
  client, and the plan tested one, without saying so.
- An area declared out of scope without the counter-evidence that its last manual round had found
  several bugs.
- A relaxed rule ("one actor at a time") with no check behind it.

None of these were wrong verdicts. They were gaps between the parts, which only a reader of the whole
package sees. Fix the blocker and major findings (small fix agents, one per group of findings) before
the checkpoint.

## Security findings

Reading code for rules and rights regularly turns up security and privacy suspicions. Handle them
apart from ordinary findings, because a wrong or careless ticket here does damage.

1. Keep them in the register under their own types, and never mix them with routine bug drafts.
2. Draft each one in plain language: what is wrong, where in the code, what to do, done when.
3. **Re-verify each one on the current main branch** just before it goes to the owner. The analysis
   commit may be days old, and a ticket about fixed code costs trust.
4. **Hold the doubtful ones** until their scenario has run or a product owner has answered.
5. File only after the owner approved each text, one by one. Write the ticket key back into the register.

Expect some to be declined. In one effort eight were filed and half were later closed as accepted
risk, mostly because they concerned internal stages only. That is a normal outcome: record it in the
"Not defects" section with the reason.

## The checkpoint

**STOP.** Give the owner the review's decision list and the open questions, with your recommended
defaults. Work may continue on the defaults; whatever a question blocks stays blocked. Record every
answer in the decisions section of `open-questions.md` and in the ledger. Answers often need one
clarifying round, so collect the decisions in one batch rather than one message per question.

## Traps

| What happened                                                                                                 | Rule                                                                                                                          |
| ------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| An exclusion phrase in an area brief made the agent leave out scheduled jobs that were in scope.              | Scoping words are applied literally. Check each filled brief against `PLAN.md`.                                               |
| Expectations were taken from old pages (labels, menu paths).                                                  | Derive expectations from the code and the current label files; cite the page only as the source of the intent.                |
| Some expectations could only be guessed (a repetition rule, labels inside a client the agent could not read). | Write the scenario anyway, mark the guess, raise an open question with an owner. The first run or an expert settles it.       |
| A code-only suspicion was written up as a fact.                                                               | Suspicions are hypotheses with a confirming scenario. One did not reproduce in the first run, and its scenario was rewritten. |
| The reviewer was given the orchestrator's summary.                                                            | Give material, not conclusions.                                                                                               |
| The owner got questions one at a time.                                                                        | Batch them, each with a default and what it blocks.                                                                           |
| A usage limit stopped the reviewer mid-review.                                                                | Continue the same agent by message; a restarted reviewer repeats the spot-checks already done.                                |
