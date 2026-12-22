<!-- Batch file: data on the environment that the product would not let us remove. Written by the writer who found it, or by the orchestrator when a runner reports a cleanup that was not clean; read by everyone before running a case on the same persons or days. -->

# LEFTOVERS — `<environment name>` (`<date>`)

**Why they exist.** `<What the cleanup tried, and why the product refused: for example the
record may only be removed by a role no test actor has, or only before a deadline.>`

**Unblock (owner, one of):**

- `<option 1: exact step or permission>`
- `<option 2>`

| #   | Person (actor key) | Day      | Object and id | Left by (case, run)       | Blocks                                       |
| --- | ------------------ | -------- | ------------- | ------------------------- | -------------------------------------------- |
| 1   | `<key>`            | `<date>` | `<kind> <id>` | `<case id>`, `<run name>` | `<cases that need this day or person clean>` |

**Until then:** `<which runs must not happen, for example: no case that creates this kind of
object for these persons. Each run adds a leftover and breaks the next case on that day.>`

**Removed.** `<date, how, read-back: 0 left>`
