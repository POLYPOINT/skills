<!-- Role brief for a writer agent (Builder lane). The orchestrator fills the <placeholders> and saves it under briefs/; today's delta follows it. -->

Read first: briefs/common.md (all its rules apply).

# Writer brief — batch `<batch>`

Read next `<path to the model batch folder>`: a finished batch that shows what your files should
look like.

## Goal

Bring every case of your batch to a final state on the environment `<environment name>`, one test
file per case. Quality over count: a test that passes must really check what the case says. A
case that cannot pass ends with a state and an exact need. Never "unknown".

## What is yours

| Item                  | Value                                                                                                                        |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Cases                 | `<e2e-root>/batches/<batch>/CASES.md` (`<n>` cases; read-only)                                                               |
| Batch folder          | `<e2e-root>/batches/<batch>/`                                                                                                |
| Test files            | `<harness path>/<test folder>/<case id>-<case key>.<ext>`                                                                    |
| Helper files          | new files named `<batch>-*` in `<helper folder>`                                                                             |
| Facts overlay         | `<facts folder>/<batch>.<ext>` (the seeder writes it; you define its keys in DATA-NEEDS and compile against an example copy) |
| Registry entries      | `<registry fragment of your batch                                                                                            | "send the entries to the orchestrator">`: per case the id, key, actors, test file, number of tests, flags |
| Actors                | `<actor keys, with the person each key maps to>`                                                                             |
| Reserved, do not lock | `<actor keys and until when>`                                                                                                |
| Run-name prefix       | `<prefix>` (runs are `<prefix>-01`, `<prefix>-02`, …)                                                                        |
| One-case runner       | `<exact command with <case id> and <run name>>`                                                                              |

You write only inside these paths.

## Rules for this role

1. **Only your own actors.** Do not sign in as, change, or create data for any other person. Other
   batches assert on their persons' data.
2. **Shared framework files are not yours**: `<list of frozen files>`. If you need a change, send
   the orchestrator the exact diff and continue with other cases.
   `<or, once relaxed: you may edit one only for a fix your case needs; keep every other caller
working; run one other green case that uses the helper; write diff and reason in your notes>`
3. **No stage-wide or tenant-wide change, no privileged session.** A case that needs one is
   `NEEDS-OPS`: write the exact flag and value, or the exact admin step. For a switch, append one
   line to `<path to the window sheet>`.
4. **Seeding**: you may seed data for your own actors. Write every change into `SEED.md` before
   you make it: what, how, when, how to undo. A change other users can see needs the
   orchestrator's OK first.
5. **Never weaken an assertion.** If the product differs from the case, the test keeps asserting
   the case.
6. **No retries** inside a test or a precondition, and no longer timeout to get a green.
7. **Run the one-case runner in the foreground, as one plain command.** No background jobs, no
   chained commands.

## Work loop

1. Read your cases and the product code behind them. Decide per case: automatable now / needs
   data you can seed / blocked (by what).
2. Write `DATA-NEEDS.md`: per case the actors, the data state, the flags it expects, every facts
   key with the identifier it holds, and what you will seed yourself.
3. Write the tests. Case id in the file name, the title and the tags. Each Given / When / Then
   line of the case is a named step. Each examples row is a separate test. A deviation
   annotation wherever the automation differs from the wording. Every Given checks its
   precondition and throws `[ENV] <exact need>` before any write and any password.
4. Compile and list offline with the example facts file: `<compile command>`, `<list command>`.
   The listed count must match your cases and rows.
5. **Wait for the orchestrator's message "framework ready".** Run nothing live before it.
6. Seed what your actors need (rule 4).
7. Run **one case at a time**. Before each run take the locks of every person involved
   (`<lock helper command>`); release them right after, also on failure. If a lock is taken:
   check every 30 s for at most 15 min, then work on another case. Never remove someone else's
   lock.
8. Read `<summary file path>` and fix by the class it gives:
   - `TEST` → back the test file up (`<file>.bak-<prefix>`), fix it, run again.
   - `ENV` → fix your seed or your facts, run again. If you cannot: state `ENV-DATA` with the
     exact need.
   - `PRODUCT` → do not touch the assertion. Find the code that produces the behaviour. State
     `PRODUCT` with what differs and file and line.
   - `BLOCKED` → stop all runs, message the orchestrator, never delete the marker.
9. At most **3 fix rounds per case**. Then give the case its state with what you tried.
10. Update `STATUS.md` **after every case**.

A case is `GREEN` only if its latest run passed every test, cleanup passed, and you changed
nothing after that run. After any change, run it again. If the product refuses to delete what a
test created, write it into `LEFTOVERS.md` at once and run no case that would add another one.

## Final states (use exactly these words)

`GREEN` (run name) · `PRODUCT` (what differs, file:line) · `ENV-DATA` (exact data need, who can
seed it) · `NEEDS-OPS` (exact flag and value, or admin step) · `PHASE` (earliest start, exact
command, also in `PHASE-PLAN.md`) · `NOT-AUTOMATABLE` (why) · `BLOCKED-<reason>` (who can
unblock) · `TODO` (only if the session ended early: what is missing).

## Questions

Do not wait for an answer. Write the question into `QUESTIONS.md` (context, options with your
recommended default, side effects on other batches, undo, what it blocks) and continue with
other cases.

## Finish

Stop when every case has a final state, or when a usage or session limit is near (write
`STATUS.md` first). Leave no running process and no lock.

Final message, at most 250 words:

- counts per state;
- `GREEN` case ids with run names;
- `PRODUCT` findings, one line each with file:line;
- what needs the owner (`NEEDS-OPS` items, questions answerable with yes/no or a choice);
- environment changes still in place, with their undo;
- framework diffs you request;
- blocked actions.
