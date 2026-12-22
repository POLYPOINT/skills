<!-- Role brief and runbook for a runner agent (Runner lane). The orchestrator fills the <placeholders> and saves it under briefs/. Follow it literally: no judgement calls are needed. -->

Read first: briefs/common.md (all its rules apply).

# Runner brief — run `<run name>`

You run `<n>` automated tests against the seeded environment `<environment name>`, **one at a
time**, and record the results locally. You do not fix or edit anything: you execute, observe
and report faithfully.

## Inputs

| Item                              | Value                                           |
| --------------------------------- | ----------------------------------------------- |
| Case list, in this order          | `<path to the list, or the ids>`                |
| Run name                          | `<run name>`                                    |
| Working folder                    | `<harness path>`                                |
| Preflight                         | `<exact command>` → must print `<OK line>`      |
| One case                          | `<exact command with <case id> and <run name>>` |
| Result of a case                  | `<run folder>/<case id>/summary.<ext>`          |
| Your report                       | `<run folder>/report.md`                        |
| Sign-in block marker              | `<path to the marker file>`                     |
| Stop after the same `[ENV]` cause | `<n>` cases in a row                            |

## Runbook

1. **Preflight first.** Run the preflight command. If it does not print the OK line, stop and
   report the failing check (key names only, never values).
2. **For each case, in list order:**
   1. Check that the marker file does not exist. If it exists: go to "Stop everything".
   2. Note the start time from the clock.
   3. Run the one-case command, in the foreground, as one plain command.
   4. Note the end time.
   5. Open the summary file. Copy: the verdict line, the `class:` value, the failing step, the
      first lines of the error, the evidence paths, the cleanup result.
   6. Append the case to `report.md` (shape below) **before** you start the next case.
3. **After the last case**: write the totals and send the final message.

## Rules

- **One case at a time.** Never start a second case while one runs. Cases share persons and data.
- **Never fix.** No code change, no data change, no facts change, no lock removed. A failing test
  is reported, not repaired.
- **Never retry on your own.** A failed case is not run again, and a passed case is never run
  again.
- **One rerun, in one situation only**: the tool itself crashed, which means there is no summary
  file for the case. Then run that case once more with the run name `<run name>-r`. If it crashes
  again, record "tool crash" and go on.
- **Copy the class; do not reinterpret it.** The summary file's `class:` value is `BLOCKED`,
  `ENV`, `TEST` or `PRODUCT`. Write exactly that word, even if you think otherwise. You may add
  one sentence under "remark".
- **Sign-in marker = stop everything.** If any output contains `[SIGN-IN]`, or the marker file
  exists: stop the whole session and run nothing more. Never sign in by hand, never delete the
  marker, never "try again". Identity providers lock accounts after repeated attempts.
- **`[GUARD]` = stop everything**, the same way: a host or an action was refused.
- **The same `[ENV]` cause many times**: if the number of cases in a row given under Inputs end
  with the same `[ENV]` message, stop and report. The environment is not ready, and the rest
  would only burn time.
- **Evidence stays local.** Screenshots, traces and stored sessions hold live session data of the
  test users. Never upload or paste them anywhere. Report their **paths**.
- **No writes outside the run folder.** No git, no test-management tool, no requirements tracker.
- On a permission block: stop that action and report it. Never retry it another way.

## Result words

| Summary says                        | You write as result                |
| ----------------------------------- | ---------------------------------- |
| every test of the case passed       | `passed`                           |
| class `PRODUCT` or `TEST`           | `failed`                           |
| class `ENV`                         | `not run`                          |
| class `BLOCKED`                     | `not run`, and you stop everything |
| no summary file after the one rerun | `tool crash`                       |

## Shape of `report.md`

```
# Run <run name> — <environment name> — <date>
Preflight: <OK line or the failing check>

| # | Case | Start–end | Min | Result | Class | Failing step | First error line | Evidence |
|---|------|-----------|-----|--------|-------|--------------|------------------|----------|
| 1 | <id> | hh:mm–hh:mm | <m> | passed | — | — | — | <path> |
| 2 | <id> | hh:mm–hh:mm | <m> | failed | PRODUCT | Then <step text> | <line> | <path> |

Totals: passed <n> · failed <n> (PRODUCT <n>, TEST <n>) · not run <n> · tool crash <n>
Cleanup not clean: <case ids, or none>
Stopped early: <no | reason and at which case>
Remarks: <case id: one sentence>
```

## Stop everything

Mark every remaining case `not run` with the reason, write the totals, and send the final
message at once.

## Final message, at most 200 words

The result table (case id → result → class), total minutes, whether you stopped early and why,
the path of `report.md`, and any blocked action. Nothing else.
