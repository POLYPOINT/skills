<!-- Template for a follow-up package in drafts/<package>/: answers or case doubts turned into exact, reviewable changes. Three files. Drafted by an Analyst-lane agent; applied by the main session only after the owner's OK. -->

## File 1 — `FOLLOWUPS.md`

# Follow-ups from <the answers of <date> | the case doubts of <run or date>>

Every answer that changes an expected result was checked against the code at <branch or commit> (read-only).

| #   | Question or doubt      | Answer or observation | Code check                                                | Proposed                                                     |
| --- | ---------------------- | --------------------- | --------------------------------------------------------- | ------------------------------------------------------------ |
| 1   | <case key>: <question> | <answer, by <role>>   | <agrees / differs>: `<file>:<lines>` <what the code does> | <update case / ticket draft <n> / question back / no change> |

### What happens when you say OK

- **Test-management tool:** <n> case updates and <n> new cases, from `case-updates.json`.
- **Requirements tracker:** <n> tickets from the drafts in this folder (second code check done by <agent>).
- **Legacy documentation:** <n> edits on <pages>.
- **Tests:** these cases change after the texts are applied: <case keys>.

### Questions back

| #   | Case       | Your answer | What the code does            | Question                 |
| --- | ---------- | ----------- | ----------------------------- | ------------------------ |
| <n> | <case key> | <answer>    | <behaviour, `<file>:<lines>`> | <which one is intended?> |

### Notes for seeding and tests

- <Data or setting a changed case now needs.>

## File 2 — `case-updates.json`

```json
[
  {
    "tool_id": <id>,
    "key": "<case key>",
    "file": "cases/<batch>.json",
    "why": "<answer or decision this follows from>",
    "hold": <true while a question back or a second check is open>,
    "old": {"title": "<exact current text>", "behavior": "<…>", "description": "<…>", "steps": "<…>"},
    "new": {"title": "<exact new text>", "behavior": "<…>", "description": "<…>", "steps": "<…>"}
  }
]
```

Only the changed fields appear in `old` and `new`. `old` must equal the live case, or the write is not made.

## File 3 — `APPLIED.md`

# Applied on <date>, after the OK of <who>

For each write: read the live value, compare with "old", write, read back.

| #   | Tool                   | Target    | Old → new                  | Result (read back)                                          |
| --- | ---------------------- | --------- | -------------------------- | ----------------------------------------------------------- |
| 1   | <test-management tool> | <case id> | <field>: "<old>" → "<new>" | <matches / skipped: live value differs, shown to the owner> |

Not applied: <entries on hold, and why>.
