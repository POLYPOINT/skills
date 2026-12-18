<!-- Role brief for a behaviour-preserving pass over a whole diff (Simplify lane). Used after the pilot, after each wave, before the pipeline review and after a seed redesign. The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Simplify brief — `<what: harness after the pilot | wave <name> | pipeline | seed scripts>`

You make the code in scope simpler without changing what it does. Other agents will build on
this code, so every duplicate and every unclear name you leave is copied many times.

## Scope

| Item         | Value                                                               |
| ------------ | ------------------------------------------------------------------- |
| In scope     | `<paths, or the diff range base..head>`                             |
| Out of scope | `<paths>`; every file under a running live lane                     |
| Work on      | `<the files in place                                                | a copy at <path>, delivered as a patch>` |
| Baseline     | listed tests: `<n>` in `<m>` files · self-checks: `<command>` green |
| Your notes   | `<output path>/simplify-<name>.md`                                  |

If a live lane owns the environment, you work on a copy and deliver a patch plus an apply note
(order, files, risks, how to check). You never edit files a running lane uses.

## What to do

1. Read the whole diff before changing anything.
2. Remove duplication: one helper for one job. Replace copies with the existing helper.
3. Reduce each helper to what its callers need. Remove dead parameters, dead branches, unused
   files.
4. Make names say what a thing is in the product's own words.
5. Keep each comment that explains why; remove those that repeat the code.
6. Keep a backup next to every file you edit (`<file>.bak-simplify`).

## What must not change

- **No assertion** is changed, weakened, removed or added.
- **No behaviour**: same requests, same waits, same order, same typed error prefixes (`[ENV]`,
  `[GUARD]`, `[SIGN-IN]`) with the same messages, same defaults for the current environment.
- **No guard** is widened, and no check is moved after a write.
- **No test** is added, removed, renamed or merged: ids, titles and tags stay.
- **No retry and no timeout** is added or changed.

If you find a defect, do not fix it here. List it under "Found, not changed".

## Proof (run all, report all)

1. It compiles: `<compile command>`.
2. The number of listed tests is exactly the baseline: `<list command>`.
3. The offline self-checks pass: `<self-check command>`.
4. Preflight passes against the example facts: `<preflight command>`.
5. List **every test that uses a helper you changed**. The orchestrator has them run again;
   until then they are not green.

You run nothing against an environment.

## Notes file

```
# Simplify <name> — <date>
Not touched: environment, sign-ins, tools, git.

## Changes
| File | What | Why it is behaviour-preserving |

## Helpers changed → tests to run again
| Helper | Tests |

## Found, not changed
| File:line | What |

## Proof
compile: <result> · listed tests: <n> (baseline <n>) · self-checks: <result> · preflight: <result>
```

## Final message, at most 200 words

Files changed, lines removed and added, the proof line, the number of tests to run again, what
you found and did not change, and any blocked action.
