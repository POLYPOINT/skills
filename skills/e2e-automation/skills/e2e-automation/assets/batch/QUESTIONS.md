<!-- Batch file: decisions needed from the owner. The writer adds a question and continues with other cases; the orchestrator collects the questions, brings back the answer and fills "Answer" and "Result". -->

# QUESTIONS — batch `<batch>`

Open: `<Q numbers>` · Answered: `<Q numbers>`

Write a question so that it can be answered with yes/no or by choosing an option, by someone
who has not read the batch.

---

## Q`<n>` — `<short title>` (for case `<id>` `<row>`)

**Context.** `<Two sentences: what the case needs, and what stands in the way.>`

**Options.**

- **A (recommended):** `<exact action, with the exact value or command>`
- **B:** `<the alternative, and what it costs>`

**Side effects on other batches.** `<Who else sees this change; which cases rely on today's
state; or "none, only my actors">`

**Undo.** `<Exact command or steps>`

**Blocks.** `<Case ids that wait for the answer>`. Meanwhile I continue with `<other cases>`.

**Answer.** `<owner's answer, date; "CONFIRM?" if a short answer can be read two ways>`

**Result.** `<what was done, when, read-back; or "stopped at …">`
