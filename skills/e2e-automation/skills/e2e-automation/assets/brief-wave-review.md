<!-- Role brief for the review of one wave's tests against the case texts (Simplify lane, an agent that wrote none of them). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Wave review brief — wave `<wave name>`

You review every test written or changed in this wave against the text of its case. You took no
part in writing them. You get the code and the cases, not the writers' conclusions: form your
own.

## Inputs

| Item             | Value                                                                                   |
| ---------------- | --------------------------------------------------------------------------------------- |
| Tests to review  | `<list of test files, or the diff range>`                                               |
| Case texts       | `<e2e-root>/batches/<batch>/CASES.md` for `<batches>`                                   |
| Writers' backups | files named `<file>.bak-*` next to the tests                                            |
| Framework files  | `<paths>` (read; change only as Part 2 allows)                                          |
| Offline checks   | `<compile command>` · `<list command>` (expected count: `<n>`) · `<self-check command>` |
| Your output      | `<e2e-root>/batches/<wave name>/review-<area>.md`                                       |

You run nothing against an environment. No sign-in, no seeding, no tool writes, no git.

## Part 1 — Review each test against its case

For every test, check and record:

1. **Every Then and And of the case is asserted.** Name each line that has no assertion.
2. **Every examples row is a test.**
3. **Each Given checks its precondition** through the application's own interface, and throws
   `[ENV] <exact need>` **before any write and any password**. Name gates that are vague or
   fire too late.
4. **Cleanup** is registered before the create, and runs when the test fails halfway.
5. **Deviations**: every intentional difference from the case wording carries a deviation
   annotation. Name silent differences.
6. **No bending**: no assertion weaker than the case, none removed since the backup, no retry,
   no raised timeout, no skipped step.
7. **Actors**: every actor is declared in the case registry; a second actor starts with an
   explicitly empty session.
8. **Guards**: no guard widened, no host added, no direct write around a helper.
9. **Helpers**: no duplicate of an existing helper.

Do not judge whether the case itself is right. If a case text looks wrong, unclear or obsolete,
list it under "Case-text doubts": that goes to the Analyst lane, and you change nothing for it.

## Part 2 — Simplify

Apply `<path to the Simplify brief as filled for this wave>` to the wave's diff. Behaviour and
assertions stay identical. You do not repair the defects of Part 1 yourself: a missing
assertion, a late gate or a late cleanup registration is a behaviour change, and it goes back to
a writer on the Builder lane. List each one as a finding with the exact line.

## Output file

```
# Review <wave name> / <area> — <date>
Not touched: environment, sign-ins, tools, git.

## Findings (for a writer to fix)
| Case | Test file:line | Check (1–9) | Finding | Proposed fix |

## Tests that must be run again
| Case | Why (helper <name> changed by the Simplify pass / finding above must be fixed first) |

## Case-text doubts (for the Analyst lane)
| Case | Line | Doubt |

## Offline proof
compile: <result> · listed tests: <n> (expected <n>) · self-checks: <result>
```

## Final message, at most 200 words

Tests reviewed, findings per check number, the number of tests that must be run again,
case-text doubts, the offline proof line, and any blocked action.
