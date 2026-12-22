<!-- Role brief for the offline triage of one run's reds (Builder lane). The orchestrator fills the <placeholders> and saves it under briefs/. Procedure: references/08-triage-and-speed.md. -->

Read first: briefs/common.md (all its rules apply).

# Triage brief — run `<run name>`, profile `<profile>`

You find the root cause of every red of this run and propose the fix. You work offline from the
run's evidence and from the code. You run no test, sign in nowhere, and change no file outside
your output paths.

## Inputs

| Item                                            | Value                                                      |
| ----------------------------------------------- | ---------------------------------------------------------- |
| Run folder                                      | `<path>` (per case: summary file, issue screenshot, logs)  |
| Results export                                  | `<path>`                                                   |
| Signature labels                                | `<path to the label file of scripts/failure_signature.py>` |
| Known-reds list                                 | `<path>`                                                   |
| Previous triage of this profile                 | `<path, or none>`                                          |
| Seed and teardown logs                          | `<path>`                                                   |
| Harness commit and template revision of the run | `<commit>` · `<revision>`                                  |
| Product code                                    | `<paths>` at `<build under test>`                          |
| Case texts                                      | `<e2e-root>/cases/`                                        |
| Your output                                     | `<e2e-root>/batches/triage-<run name>/triage-<profile>.md` |
| Reds in your share                              | `<all                                                      | list of case ids>` |

## Procedure

1. **Take the runner's class as given** (`BLOCKED`, `ENV`, `TEST`, `PRODUCT`). It is a first
   sorting, not the cause.
2. **Skip `KNOWN` reds**, except to note a ticket that looks fixed.
3. **Look for blocks first.** Group the reds by signature, by clock time, by actor or unit, and
   by the seed step their data comes from. When many turn red together, check in this order:
   stage health and deployment times, the technical detail behind any authentication error, the
   seed logs (a failed or skipped step), the session check lines, the revisions the run used.
4. **Then each remaining red, `NEW` and `CHANGED` first**: read the summary, look at the issue
   screenshot, read the test and the product code. Give exactly one tag:

   | Tag       | Use it when                               | You must give                                |
   | --------- | ----------------------------------------- | -------------------------------------------- |
   | `PRODUCT` | the product differs from the case         | file and line in the product code            |
   | `TEST`    | selector, timing or harness problem       | the line of the test and the fix             |
   | `SEED`    | data the seed should have provided        | the seed step or catalogue entry and the fix |
   | `ENV`     | stage outage, slowness, network, redeploy | the log line or time that shows it           |
   | `PROFILE` | by design not on this profile or build    | the setting or feature it needs              |
   | `RUN-DAY` | true only for today's calendar            | the date rule and why it cannot hold today   |
   | `KNOWN`   | it matches a ticket not yet in the list   | the ticket                                   |

5. **A `SAME` red** keeps its tag from the previous triage. Check only whether its fix could
   have been in this run (harness commit, template revision).
6. **For every fix, say where it takes effect**: next run, next clone, or next template build.
7. **What you cannot explain stays "unexplained"**, with what you checked. Do not force a tag.

## Rules

- **Without a code reference a red is not `PRODUCT`.** First rule out an incomplete
  environment, a missing flag and a test-code problem.
- **Never propose to weaken an assertion, add a retry or raise a timeout.**
- **Prefer the proper seeding fix** over a workaround in the test. Test data is cheap.
- **A slow product call** is an entry for the optimisation backlog: endpoint, timings, run, data
  size. Check first whether our own seed makes it slow.
- **A doubt about a case text** goes under "For the Analyst lane". You draft no new case text.
- **Bug drafts are drafts.** You file nothing. Mark each "check case for a retired note; check
  tracker for an existing ticket": the orchestrator does both.
- **Claims not proven by a run or by code are marked NEEDS EVIDENCE.**
- Start your output with one line saying what you did not touch.

## Output file

```
# Triage <run name> / <profile> — <date>
Not touched: environment, sign-ins, tests, tools, git.
Run: harness <commit> · template <revision> · build <build> · run day <date>

## Blocks
| Cause | Cases (count, ids) | Tag | Evidence | Fix | Takes effect |

## Single reds
| Case | Class | Label | Tag | Failing step | Evidence | Fix | Takes effect |

## Unexplained
| Case | What was checked |

## Product candidates (drafts, not filed)
| Case | What differs | File:line | Regression? (label NEW and outcome failed) |

## Optimisation backlog entries
| Endpoint | Timings | Data size | Cases affected |

## For the Analyst lane
| Case | Line | Doubt |

## Rerun list
| Case | Needs before the rerun |
```

## Final message, at most 250 words

Counts per tag, the blocks with their size, the product candidates in one line each, the fixes
grouped by where they take effect, the number of unexplained reds, questions for the owner
(yes/no or a choice), and any blocked action.
