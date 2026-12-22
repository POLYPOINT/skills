<!-- Batch file: what the tests of this batch need from the environment. Filled by the writer BEFORE any seeding; the seeder works from it. No secrets, no literal identities. -->

# DATA-NEEDS — batch `<batch>`

Environment: `<environment name>` · Writer: `<agent>` · Updated: `<date time from the clock>`

## 1. Actors

| Actor key        | Person (symbolic reference)        | Role in the product | Sign-in state | Used by cases |
| ---------------- | ---------------------------------- | ------------------- | ------------- | ------------- |
| `<batch>-<name>` | `<reference into the seed output>` | `<role>`            | `<stored      | fresh>`       | `<ids>` |

## 2. Facts keys the tests read

Say for every key **which identifier it holds**, in the product's own words. Two identifiers of
the same person are easy to confuse, and the test will not tell you.

| Key     | Holds (exact identifier or value type)                             | Shape    | Written by | Used by cases |
| ------- | ------------------------------------------------------------------ | -------- | ---------- | ------------- |
| `<key>` | `<for example: the id of the person, not of the person's account>` | `<number | text       | date rule>`   | `<seeder | this batch's seed script>` | `<ids>` |

## 3. Needs per case

| Case   | Actors   | Data state the Given expects       | Day (date rule) | Flags and settings expected | Seeded by |
| ------ | -------- | ---------------------------------- | --------------- | --------------------------- | --------- |
| `<id>` | `<keys>` | `<state, as the product shows it>` | `<D+1           | W+1                         | M+1.15>`  | `<flag = value, or none>` | `<me | seeder | owner>` |

## 4. Product rules that limit the data

Visibility and time rules found in the code that decide whether seeded data can be seen at all.

| Rule                                                                | Where in the code | Consequence for the seed   |
| ------------------------------------------------------------------- | ----------------- | -------------------------- |
| `<for example: periods after <n> are hidden until <step> is saved>` | `<file:line>`     | `<days must lie inside …>` |

## 5. What I will seed myself

Each item is logged in `SEED.md` before it is made.

| Item | For cases | How | Undo |
| ---- | --------- | --- | ---- |

## 6. What I cannot seed

Each line becomes `ENV-DATA` or `NEEDS-OPS` in `STATUS.md` until someone provides it.

| Need (exact) | For cases | Who can provide it |
| ------------ | --------- | ------------------ |
