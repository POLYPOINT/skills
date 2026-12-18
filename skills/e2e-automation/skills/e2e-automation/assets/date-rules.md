<!-- Cheat sheet for date rules. Copy it into seed-catalogue/ and give it to every writer and seeder. The Builder fills the product limits at the bottom; the grammar stays as it is. Reference resolver: scripts/date_rules.py. -->

# Date rules — one page

No calendar date in a test, a facts file or a seed script. Write a rule; the resolver turns it into a
date at run time, per case, from the run day `D` (computed in the product's time zone).

## Grammar

| Rule              | Meaning                                                                | Kind             | Use it for                                                                     |
| ----------------- | ---------------------------------------------------------------------- | ---------------- | ------------------------------------------------------------------------------ |
| `D`, `D+n`, `D-n` | The run day, n days later, n days earlier                              | today-relative   | "today", "yesterday", "tomorrow" of a second phase, deadlines counted from now |
| `W`, `W+n`, `W-n` | The Monday of the run day's week, n weeks later, n weeks earlier       | weekday-relative | Seeded calendar days that must be a given weekday                              |
| `W+n.tue`         | That week's Tuesday (`mon tue wed thu fri sat sun`)                    | weekday-relative | The same                                                                       |
| `M`, `M+n`, `M-n` | The first day of the run day's month, n months later, n months earlier | month-relative   | Month totals, month views                                                      |
| `M+n.dd`          | Day `dd` of that month; an error when the month has no such day        | month-relative   | A fixed day of a month                                                         |
| `M+n.last`        | The last day of that month                                             | month-relative   | Period ends, whatever the month's length                                       |

## Examples

| Rule       | Run day Thu 2030-05-16 | Run day Sat 2030-05-18 | Note                                                |
| ---------- | ---------------------- | ---------------------- | --------------------------------------------------- |
| `D`        | Thu 05-16              | Sat 05-18              | Moves with the run day, and so does its weekday     |
| `D-1`      | Wed 05-15              | Fri 05-17              |                                                     |
| `D+1`      | Fri 05-17              | Sun 05-19              | "Tomorrow" can be a Sunday                          |
| `W`        | Mon 05-13              | Mon 05-13              | The same day for every run day of the week          |
| `W.wed`    | Wed 05-15              | Wed 05-15              | Past on both run days; still future on a Monday run |
| `W+1.tue`  | Tue 05-21              | Tue 05-21              | Next week: future on every run day                  |
| `W-1.sun`  | Sun 05-12              | Sun 05-12              | Last week: past on every run day                    |
| `M`        | 05-01                  | 05-01                  |                                                     |
| `M+1.15`   | 06-15                  | 06-15                  |                                                     |
| `M-1.last` | 04-30                  | 04-30                  |                                                     |
| `M+1.31`   | error                  | error                  | June has 30 days: use `M+1.last`                    |

Check rules before a run with the reference resolver in the skill's `scripts/` folder:

```
date_rules.py --run-day <YYYY-MM-DD> <rule> <rule> …
date_rules.py --run-day <YYYY-MM-DD> --check <rules file> --window <days back>:<days ahead> --span 365
```

The second form resolves every rule for each run day of a year. It finds the rules that break only on some
run days, and the days that leave the write window.

## Choosing the kind

1. Must the day be a certain weekday, or sit in seeded calendar data? → a `W` rule.
2. Is the day defined by its distance from now (inside a write window, a deadline, a second phase)? → a `D`
   rule. Its data is created by the run-day hook, not baked into a template.
3. Is the day defined by a month (a total, a period, a month view)? → an `M` rule.
4. Never mix kinds for one piece of data. A day of this week (`W.wed`) used as "a future day" is past on
   most run days; use `W+1.wed`.

## Traps

- **Any weekday.** A run can start on any day of the week. For each rule ask on all seven run days: does a
  day meant to be future stay future, and a day meant to be past stay past?
- **Month start.** `W-1` and `D-7` fall into the previous month early in the month. If the case needs "this
  month", use an `M` rule.
- **Short months.** `M±n.29`, `.30` and `.31` do not exist in every month. Prefer `.last`, or days up to 28.
- **Lazy resolution.** Resolve a rule when its case starts, never all rules at load. One rule without a
  valid day would otherwise stop every case.
- **Holidays and weekends.** A resolved day can be a public holiday or a weekend day. If the case needs a
  working day, check it in the precondition; the case then ends `[ENV] calendar: <reason>` on such a day.
- **Year end.** A week label that crosses the year end carries the year of its last day. Compare dates as
  values, never as rendered text.
- **Midnight.** A run that crosses midnight has a new `D`. Recompute before every write that depends on it.
- **Scheduled jobs.** Jobs at fixed hours create, clear or change data. A case that depends on one runs in
  the stage after it.
- **Never bend.** A case whose intent cannot hold on today's run day is not rewritten to pass. It ends
  `[ENV] calendar: <reason>`, and the owner decides.

## Product limits (fill in per project)

The date helper asserts these and throws `[ENV] calendar: <limit>` when a resolved day falls outside.

| Limit                                | Value                                                                                                      | Applies to                  |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------------- | --------------------------- |
| Writes on past days accepted back to | `<D-n>`                                                                                                    | `<which objects>`           |
| Changes published forward to         | `<D + n months>`                                                                                           | `<which interface>`         |
| Visible only after                   | `<condition, for example a step that releases that month>`                                                 | `<which screens>`           |
| Scheduled jobs                       | `<hh:mm, product time zone>`: `<what it changes>`                                                          | `<which cases wait for it>` |
| Template anchor                      | `<the Monday the seeded calendar starts from>`; the run day's week must be a whole number of weeks from it | all `W` rules               |
