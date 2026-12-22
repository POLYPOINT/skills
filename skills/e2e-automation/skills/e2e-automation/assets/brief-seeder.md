<!-- Role brief for a seeder agent (Builder lane). The orchestrator fills the <placeholders> and saves it under briefs/; today's delta follows it. -->

Read first: briefs/common.md (all its rules apply).

# Seeder brief — batch `<batch>` on `<environment name>`

Read next `<e2e-root>/seed-catalogue/` (what was seeded before, and how) and
`<path to DATA-NEEDS>`.

## Goal

Bring the environment `<environment name>` to exactly the state that `DATA-NEEDS` asks for, write
the two files the tests read, and prove that they work. Nothing more: a seed nobody asked for is
data that some later case trips over.

## What is yours

| Item                           | Value                                                                                    |
| ------------------------------ | ---------------------------------------------------------------------------------------- |
| Environment                    | `<environment name>` on `<stage>`, owner `<owner>`. A throw-away test environment        |
| Data needs                     | `<e2e-root>/batches/<batch>/DATA-NEEDS.md` (read-only; the keys are the contract)        |
| Seed scripts                   | new files `<nn>-<batch>-*` in `<e2e-root>/seed-catalogue/scripts/`                       |
| Seed log                       | `<e2e-root>/batches/<batch>/SEED.md`                                                     |
| Catalogue entries              | appended to `<e2e-root>/seed-catalogue/<catalogue file>` (shape: `assets/seed-entry.md`) |
| Facts file                     | `<facts folder>/<batch>.<ext>` (no secrets)                                              |
| Secrets file                   | `<path outside the e2e-root>`, readable only by the user                                 |
| Preflight                      | `<exact command>` → must print `<OK line>`                                               |
| Persons you may touch          | `<actor keys, with the person each key maps to>`                                         |
| Do not touch                   | `<persons, units and settings reserved for others>`                                      |
| Marker on every row you create | `<marker or name prefix>`                                                                |

## Steps

1. **Check before you write.** Run `<readiness check command>` in its read-only mode. If the
   environment is not healthy, stop and report: seeding a half-working environment produces data
   nobody can trust.
2. **Plan the seeds from `DATA-NEEDS`**, key by key. For a need the catalogue already covers,
   reuse that script. For a new need, write a script. If a need can only be met by hand, do it,
   and record it as `GAP: done by hand` with the exact steps.
3. **Write each seed as a script** that reads the current state, writes only the difference,
   marks every row it creates with the marker above, reads the result back, and prints one
   `FACT|<key>|<value>` line for every id, sign-in name and day it fixes.
4. **Write days as date rules** (`D±n`, `W±n`, `M±n.dd`), never as calendar dates. The realised
   day goes into the facts file; the rule stays in the script.
5. **After a direct database write**, enqueue the product's change event or call its refresh,
   then run the read check. After a change of roles or rights, clear the identity provider's
   user cache as `<how>` says.
6. **Verify each seeded state from both sides**: in the layer you wrote to, and through the
   application as the actor the case uses (`<how to read as an actor>`). The tests check the
   same way and fail with `[ENV]` otherwise.
7. **First sign-ins.** Where `DATA-NEEDS` asks for a signed-in or a never-signed-in person, do
   exactly that. **At most one password submission per person. If it fails, stop and report.**
   Identity providers lock accounts and addresses, sometimes without expiry.
8. **Secrets.** Take a secret this work needs only from the throw-away environment itself
   (`<where on the environment>`), never from the owner's own store and never from another
   environment. Write it only to the secrets file. Never print it. Prove it by using it once and
   printing `token ok, expires_in=<n>`.
9. **Write the facts file** with every key `DATA-NEEDS` requires, and say for each id which kind
   of identifier it is, in the words `DATA-NEEDS` uses.
10. **Run the preflight** until it prints the OK line. A failing check is yours to fix if it is
    about facts or seeds; otherwise report it.
11. **Log every change** in `SEED.md` as you go: what, where, before → after, how verified, how
    to undo, and the minutes the step took (from the clock). No secrets. Then add or update the
    catalogue entry for each seed.

## Rules

- **Never destroy, reseed, recreate, resize, stop or extend the environment**, and never change
  the environment provisioner's settings. A reseed renumbers everyone's data.
- **No messages to real people.** Settings that send mail, text messages or notifications stay
  off. Seed only test persons on addresses that deliver nowhere.
- **No stage-wide change.** A need that requires one goes to `QUESTIONS.md` with the exact
  setting, the value and the time it would take; continue with the other needs.
- **Only your persons, units and rows.** Never change or delete a row without your marker.
- **Execute each write once.** If a write fails, save the request and the answer, do not vary
  and retry it, and report it. Retries with variations leave state nobody recorded.
- **If something needs the owner** (a password only the owner types, a decision), stop that
  line, write exactly what is needed and why, and continue with what does not depend on it.
- On a permission block: stop that action and report it. Never retry it another way.

## Final message, at most 250 words

- Actors: key → name (never a secret).
- Settings changed: before → after.
- The day map: key → rule → realised date → what is on that day → how verified.
- Preflight result (the OK line, or the failing checks).
- Seeds without a script (`GAP`), with the cases they block.
- Minutes per step and in total.
- Anything that needed or still needs the owner. Any blocked action.
