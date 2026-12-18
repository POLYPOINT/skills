<!-- Gap register: every provisioning step that has no script. Lives in seed-catalogue/ next to the step manifest. The Builder adds a row the day a seed is done by hand, and closes it when a script replaces the manual steps. -->

# Gap register — `<project>`

A gap is a seed that still needs a human or an agent at run time. The pipeline runs in skip-gaps mode: it
records the gap, leaves out the cases it blocks, and reports them as skipped with the gap id. Close gaps in
the order of "cases blocked".

| Gap      | Step        | What is done by hand            | Why no script yet                                                                     | Cases blocked                     | Profiles        | What would close it                                                  | Owner of the next move | State                                                 |
| -------- | ----------- | ------------------------------- | ------------------------------------------------------------------------------------- | --------------------------------- | --------------- | -------------------------------------------------------------------- | ---------------------- | ----------------------------------------------------- |
| `<G-nn>` | `<step id>` | `<one line; exact steps below>` | `<no interface / needs a privileged sign-in / companion client only / not yet tried>` | `<n>`: `<file with the case ids>` | `<all / names>` | `<a script / a product interface / an owner decision / an approval>` | `<name or role>`       | `<open / script in work / closed <date> by <script>>` |

## Manual steps per gap

### `<G-nn>` — `<short name>`

- **Layer:** `<a–g, as in the seed catalogue>`
- **Steps:** `<numbered, exact, with the screen or command and the values>`
- **Verify:** `<what to read back, from both sides>`
- **Undo:** `<steps, or "not needed on a fresh environment">`
- **Time by hand:** `<n>` min
- **Tried so far:** `<what was attempted to script it, and why it failed>`

## Totals (update with every change)

| Open gaps | Cases blocked in total | Closed since the last run |
| --------- | ---------------------- | ------------------------- |
| `<n>`     | `<n>`                  | `<gap ids>`               |
