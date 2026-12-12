# Phase 1 — Discovery

Read this when Phase 1 starts and when you brief an inventory agent. Phase 1 runs on the Analyst lane.

## Contents

- Purpose and outputs
- How to run the phase
- A. Map of the legacy test documentation
- B. Feature inventory from the code
- C. Existing automation and environment facts
- What "done" looks like
- Traps

## Purpose and outputs

Phase 1 answers three questions with evidence, before anyone designs a scenario:

1. What is tested by hand today, and which of it is really executed?
2. What does the product do, feature by feature, according to the code?
3. What automation and which environments already exist, and what can they safely do?

Everything later is built on these three inventories. A behaviour that no inventory lists never becomes
a scenario, so it never becomes a case and is never tested.

| Inventory                                    | Agent               | Output folder                       | Brief                                 |
| -------------------------------------------- | ------------------- | ----------------------------------- | ------------------------------------- |
| A. Legacy map                                | one                 | `analysis/sources/`                 | `assets/brief-legacy-map.md`          |
| B. Feature inventory                         | one per application | `analysis/inventory/<application>/` | `assets/brief-feature-inventory.md`   |
| C. Existing automation and environment facts | one                 | `analysis/inventory/automation/`    | `assets/brief-existing-automation.md` |

The phase ends with a proposed split into functional areas of comparable effort (`analysis/sources/areas.md`).
Phase 2 starts one agent per area from that file.

## How to run the phase

1. Fix one source commit per repository and write it into each brief. Every citation is a file and a line;
   it stays resolvable only against a known commit.
2. Fill the three role briefs. Name what is out of scope or covered by other work, so agents mark it
   "covered elsewhere" instead of analysing it again. Check your exclusion wording against the scope in
   `PLAN.md`: agents apply it literally, and it travels into the cases (see Traps).
3. Start the agents in parallel, each with the Analyst model passed explicitly. All of them are read-only:
   no builds, no environment access, no writes to any tool. They only read code, documentation and history.
   Their output folders are disjoint, which is what `SKILL.md` asks for before more than three run at once.
   Inventory C uses the environment facts of inventory A: send it `environments.md` when A hands back.
4. When an agent hands back, spot-check a few citations in the code before you accept its numbers, then
   write the ledger line.
5. When all have handed back, read the three "top findings" lists together and write the area split:
   complete `areas.md` so that every legacy flow and every inventory entry belongs to exactly one area.
   A feature that no legacy flow touches still needs an area (its own, or the nearest one); otherwise
   no area agent of Phase 2 will ever list it as a gap.
6. Copy the stage hazards into the profile and into `briefs/common.md`, which could only name
   placeholders until now.

Agents in this phase get no environment access. The hazards of each stage are only being collected
now (section C), so nobody can yet say which action there is safe.

## A. Map of the legacy test documentation

Goal: know every piece of today's manual regression, which flows are really run, and how much to trust
each source.

1. **Enumerate the whole tree mechanically.** List every node through the documentation tool's listing
   interface: id, parent, title, type, last change, word count. Do not discover pages by following links:
   a page nobody links to may still be a test somebody runs.
2. **Classify every node.** Give each node one class, a product area, and an "obsolete candidate" flag
   with the reason. A node without a class is unfinished work, not "other".

   | Class                  | What it is                                                   |
   | ---------------------- | ------------------------------------------------------------ |
   | flow                   | steps of a manual test                                       |
   | session record         | what was executed in one past regression round, with results |
   | template               | empty form for a round or a flow                             |
   | environment            | where to test, with which users                              |
   | tooling                | how to prepare or operate a test aid                         |
   | business documentation | describes the product, not a test                            |
   | findings               | bugs or observations from a round                            |
   | container              | holds other nodes only                                       |
   | other                  | none of the above; say what it is                            |

3. **Export every page you read** as a local file with a header: title, id, link, last change. The
   export is what area agents work from; they go back to the documentation tool only for pages that
   are missing here.
4. **Redact secrets on export, keep login names.** Replace every password, secret, token or PIN by
   `[redacted]`. Keep the login name: later phases need to know which test user plays which role, and
   a name is not a secret. Report every page that held a clear-text secret as a finding and recommend
   rotation, because the page history keeps the old value even after an edit.
5. **Build the flow × session matrix.** Read the records of the last regression rounds (a "session" is
   one round). For each flow, note in which rounds it was executed and with which result. The matrix
   shows practice; the flow pages only show intention.
6. **Derive the core regression set**: the flows executed in most rounds. State the threshold you
   used (in one effort: "in at least 8 of the last 12 rounds") so the owner can move it. The core set
   decides what is analysed first when an area is large, and it is the reference when someone later
   asks whether automation narrowed today's coverage.
7. **State the fidelity of every extracted source**: complete, lossy (say what was lost) or failed. A
   lossy export must not be read as "not tested". In one effort several round records could only be
   exported in a fallback format that dropped the result icons; without the fidelity note, those rounds
   would have counted as rounds in which nothing passed.
8. **Collect environment facts from the environment pages**: which stage, which tenants or accounts,
   which test users by login name, which version. Hand them to inventory C. No secrets.
9. **Propose the area split.** Group the flows into functional areas of comparable effort, measured in
   pages and words (rows come later). Set apart what other work covers and what is proposed as out of
   scope, each with the evidence for and against: an area proposed for exclusion whose last round still
   found bugs is a decision for the owner, not for the agent.

Output in `analysis/sources/`:

| File                                 | Content                                                           |
| ------------------------------------ | ----------------------------------------------------------------- |
| `tree.tsv`                           | every node with class, area, obsolete flag and reason             |
| `pages/<id>.md`                      | redacted exports with header                                      |
| `session-matrix.json`, `sessions.md` | the matrix, the rounds read, the fidelity of each                 |
| `core-set.md`                        | the core regression set and the threshold                         |
| `environments.md`                    | environment facts, plus the list of pages with clear-text secrets |
| `areas.md`                           | the proposed split: area, pages, words, core flows, notes         |

## B. Feature inventory from the code

Goal: one entry per user-visible feature of each application, complete enough that a scenario's
expectations can be written from it without opening the code again.

### The walk

Follow the code the way a request travels, one application at a time:

routes → screens → client calls → server endpoints → services.

Start at the routing definitions because they list what a user can reach. From each screen, follow the
calls its client code makes to the server endpoint that answers them, and from there into the service
that holds the rules. Features without a screen (scheduled jobs, inbound interfaces, notifications) are
found from the other end, through the completeness indexes below.

### The entry

Template: `assets/inventory-entry.md`. Every entry carries:

| Field                 | Content                                                                                                                                                                                                    |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Stable id             | `<APPLICATION>-<AREA>-<nn>`; never renumbered, because scenarios and cases cite it. `<AREA>` is the inventory's own grouping of the code; the functional areas of Phase 2 are cut later and need not match |
| Where                 | application and route, or "API only", or "job"                                                                                                                                                             |
| Roles                 | who can use it                                                                                                                                                                                             |
| Behaviour             | what the user can do                                                                                                                                                                                       |
| Endpoints             | the server endpoints behind it, with the service method; under each, every rule, validation and error code, cited by file and line                                                                         |
| Dependencies          | external or legacy systems it calls, and the version gate of each call                                                                                                                                     |
| Flags and permissions | what must be switched on, and which right is checked where                                                                                                                                                 |
| Data needed           | the state a test needs before it can exercise the feature                                                                                                                                                  |
| Existing coverage     | tests above unit level that touch it today, or "none"                                                                                                                                                      |
| Risk                  | high, medium or low, with the reason                                                                                                                                                                       |

The citations are the point of the inventory. An expectation with a file and a line can be checked by
the reviewer and by a later reader; "the server validates the date" cannot. Guesses are marked as
guesses, and "not found" is a valid entry.

### Risk from change activity

Rate risk from what changed, not from what feels important. Count the commits that touched each
feature's files since a cut-off (for example the last year or the last major release), using a path
list per feature that you keep with the inventory. Then set three bands from the distribution: high for
many commits or several recent bug fixes, low for a handful or none, medium between. Write the cut-off
and the band limits into the inventory head, and give the reason next to each rating ("12 commits, two
bug fixes last quarter"). In one effort about a fifth of all features ended up high.

### Completeness is shown with indexes, not prose

Next to each inventory, keep machine-extracted lists of everything the code exposes:

- every server endpoint, with file and line;
- every call the client code makes to a server;
- every feature-flag definition;
- every versioned call into an external or legacy system;
- the path lists used for the commit counts.

Rule: **every indexed item must be reachable from an inventory entry.** Compare the indexes with the
entries and list what is left over. Each leftover is either a missing entry (add it) or a candidate for
the "looks dead" list. This is what turns "I think I covered the application" into a claim someone
else can re-run.

Also produce:

- **A route map**: route → screen → feature id. A route without a feature id is a gap in the inventory;
  a feature without a route is API-only, a job, or unreachable.
- **A "looks dead" list** with evidence for each item (no route, no caller, flag never switched on,
  marked deprecated). Do not drop these silently: a later phase decides whether they are out of scope.
- **An area summary**: features per area with the high / medium / low counts and the change activity.
- **Top findings for the E2E design**: the five to ten facts that will shape scenarios, such as "these
  writes need the real legacy system" or "this flag changes three screens at once".

Output in `analysis/inventory/<application>/`: `inventory.md` (head with commit, scope, method, risk
bands; summary; entries), `route-map.md`, `looks-dead.md`, `indexes/` (the lists above).

## C. Existing automation and environment facts

Goal: know what can be reused, what must not be counted, and what each environment can do to you.

### Existing automation

For every test suite above unit level, record:

| Fact                         | Why it matters                                                           |
| ---------------------------- | ------------------------------------------------------------------------ |
| Framework and where it lives | decides whether helpers can be reused                                    |
| What it boots                | a suite that starts its own services proves less about a deployed system |
| Scenarios covered            | mapped to feature ids where possible                                     |
| What is mocked               | a mocked dependency is not tested                                        |
| How the CI system runs it    | on every change, on a schedule, on demand, or never                      |
| Real health                  | last real change, last run in any pipeline, disabled or skipped tests    |

**A dormant suite is a pile of building blocks, never coverage.** Coverage is what is really executed
today (fixed with the owner in Phase 0). A suite no pipeline has run for months proves nothing about
the current product, so it never justifies dropping a manual row. Its helpers, data builders and
scenario ideas are still worth listing for the Builder lane.

**Compare the mock's surface with the real integration's surface**, path by path. Where the product
talks to an external or legacy system through a mock in tests, list what the mock offers and what the
real integration offers. A mock without the write endpoints decides which scenarios need the real
system: in one effort the mock could read but not write, so every flow that writes needed a real
back end, and that single fact shaped the environment design.

### What the environment provisioner can do

Read its documentation and interface description (no calls in this phase) and record:

- what one environment contains, how long it takes to create, how long it lives, what it costs;
- whether an environment can be shared between people, and what a second person can and cannot do;
- whether it can be snapshotted or cloned, and what is renumbered or regenerated by that;
- quotas: environments per owner, address allowlists, keys;
- single-session resources: anything only one actor can use at a time (one desktop session, one
  privileged login);
- which test identities it generates itself. They change on every rebuild, so later phases must not
  rely on them.

### Hazards of each shared stage

For every shared stage, write a hazard list with evidence from the code and the configuration. The
harness guards and the common brief are later built from this list, so a missed hazard is a missed
guard.

| Hazard                  | What to look for                                                                                      |
| ----------------------- | ----------------------------------------------------------------------------------------------------- |
| Real messages           | mail, text messages, push, calls to partner systems; what gates sending, per tenant or per stage      |
| Wipe or reset endpoints | test-only or maintenance endpoints that clear data; whether they are tenant-scoped or wipe everything |
| Stage-wide switches     | flags, caches, scheduled jobs or settings that change behaviour for every user of the stage           |
| Shared registries       | anything all tenants share: identity directories, mail domains, name or id spaces                     |
| Lockouts                | what a failed sign-in costs (account, address), and who can undo it                                   |
| Production nearness     | hosts, credentials or data that are production or look like it                                        |

Output in `analysis/inventory/automation/`: `suites.md`, `mock-vs-real.tsv`, `provisioner.md`,
`stage-hazards.md`.

## What "done" looks like

Phase 1 is done when all of this holds:

- Every node of the legacy tree has a class; every page read is exported, redacted, with a header.
- The flow × session matrix and the core regression set exist, with the threshold and the fidelity of
  every round record.
- Every application in scope has an inventory whose indexes reconcile: no endpoint, client call, flag
  or versioned external call is left without an entry or a "looks dead" line.
- Every entry cites its rules by file and line against the recorded commit.
- Existing suites are listed with their real health, and none is counted as coverage unless a pipeline
  or a person runs it today.
- The mock-versus-real comparison and the hazard list of every shared stage exist.
- `areas.md` gives every legacy flow and every inventory entry one area, of comparable effort, and names
  what is set apart, with the evidence both ways.
- Clear-text secrets found on the way are reported as a finding, and none is in any file you wrote.
- The ledger in `PLAN.md` has one line per agent with its key numbers.

For planning: in one effort this phase used six agents (one legacy map, three applications, and
inventory C split in two: existing automation, provisioner) and produced about 240 classified nodes, 130 exported
pages, 12 rounds in the matrix and about 400 features.

## Traps

| What happened                                                                                                                                           | Rule                                                                                                                                       |
| ------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| A large dormant test suite looked like coverage.                                                                                                        | Ask the owner what really runs today. Count only practised regression; list dormant suites as building blocks.                             |
| An export fell back to a format that lost the results of some rounds.                                                                                   | Record the fidelity of every source. Never conclude "not tested" from a lossy export.                                                      |
| The plan quietly narrowed today's practice (several supported versions became one; a client type disappeared). An independent reviewer caught it later. | Write every narrowing as an explicit decision with the counter-evidence, including "out of scope" areas whose last round still found bugs. |
| An exclusion phrase in a brief made an agent drop items that were needed; it had to be resumed.                                                         | Your scoping words are applied literally and travel into the cases. Read each brief against the scope in `PLAN.md` before launch.          |
| Which screens the companion client embeds was stated from memory, and was wrong.                                                                        | Derive embedding from the code (bridge calls, entry menus), and record it in the route map.                                                |
| Legacy pages held clear-text passwords.                                                                                                                 | Redact on export, keep the login name, report the page, recommend rotation.                                                                |
| An agent could not write one of its output files.                                                                                                       | The agent returns the full content in its final message and the orchestrator saves it. It does not retry the write another way.            |
| A usage limit interrupted the phase.                                                                                                                    | Keep the ledger and the resume point current at every hand-back. Continue an interrupted agent by message instead of restarting it.        |
