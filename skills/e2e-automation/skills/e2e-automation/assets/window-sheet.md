<!-- Window sheet: cases that need a tenant-wide or stage-wide switch. Writers APPEND one line per case and row; only the orchestrator opens a window, runs the lines, reverts the switch and reads it back. -->

# Window sheet `<name>` — environment `<environment name>`

## How a window is run (orchestrator)

1. Take the lock for tenant-wide edits. One flag at a time; never two open together.
2. Read the current value and write it into the log below.
3. Set the value. Wait until the product has really picked it up: poll a fresh read of the
   configuration; do not sleep for a fixed time.
4. Run only the lines of this flag and value, one case at a time, each with its own locks.
5. Set the old value back. Read it back. Write the read-back into the log.
6. Release the lock. Hand each summary file back to the writer of the line.

A line may only name a key the product really reads. Anything that sends real messages or is
shared with other teams needs a slot the owner agreed to; say so in the line.

## Line format (writers)

```
<flag> <value> | <case id> [<examples row>] | <actor key> (locks <lock> <lock> …) | <exact command> | <expected>
```

- `<flag> <value>`: the exact key and the value the case needs.
- `<actor key> (locks …)`: every lock the run must hold, including all keys of the same person.
- `<exact command>`: the one-case runner command, with `<run name>` left for the orchestrator.
- `<expected>`: what a correct run shows, in one sentence, and whether the case only reads.

## Lines

```
<flag> <value> | <id> | <actor> (locks <a> <b>) | <command> --run <run name> | Given and When pass; <what the Then must show>; read-only
<flag> <value> | <id> [row 2] | <actor> (locks <a>) | <command> --run <run name> | <expected>
```

## Log (orchestrator)

| Opened   | Flag     | Before → during     | Lines run (case: result)      | Closed   | Read-back after |
| -------- | -------- | ------------------- | ----------------------------- | -------- | --------------- |
| `<time>` | `<flag>` | `<old>` → `<value>` | `<id>: passed, <id>: PRODUCT` | `<time>` | `<old>`         |
