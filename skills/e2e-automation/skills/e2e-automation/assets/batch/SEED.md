<!-- Batch file: the log of every change made on the environment for this batch. Whoever makes a change writes the entry BEFORE making it, with its undo, then adds the result. No secrets. Append only. -->

# SEED — batch `<batch>`

Environment: `<environment name>`

Rules: one entry per change. Write the entry first, make the change second, add the result
third. An entry without a result line means "may be half done": check before anything else.
Every new kind of seed also gets its entry in `seed-catalogue/` the same day.

## Still in place (keep this list current)

| Entry    | What is still changed | Undo                 |
| -------- | --------------------- | -------------------- |
| `<time>` | `<what>`              | `<command or steps>` |

---

## `<date> <time from the clock>` — `<short title>` (agent `<name>`)

- **Cases:** `<ids that need it>`
- **Layer:** `<where: which application, which record>`
- **Change:** `<field>`: `<before>` → `<after>`
- **Script:** `<exact command, or "GAP: done by hand" with the steps>`
- **Locks:** `<locks taken>`
- **Undo:** `<exact command or steps>`; fallback: `<second way>`
- **Static or per run:** `<static | per run, and why>`
- **Conflicts:** `<what must not run meanwhile; who else sees this change>`
- **Verified:** `<how it was read back, from which side>`
- **Result `<time>`:** `<done | undone | failed at step … | stopped>`; read back: `<value>`
