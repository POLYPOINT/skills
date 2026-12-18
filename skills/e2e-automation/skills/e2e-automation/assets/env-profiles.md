<!-- Environment profiles: which fixed global settings each group of cases needs, and which environment runs it. Lives in seed-catalogue/. The Builder fills it; the owner approves the number of environments (cost and quota). -->

# Environment profiles — `<project>`

One environment per profile and run. A case belongs to exactly one profile. The mapping case → profile is
kept as data in `<path to the case-profile file>`; this page explains it.

## Profiles

| Profile     | Fixed global settings (value and where it is set)                 | Cases | Environments per run                                      | Product version   |
| ----------- | ----------------------------------------------------------------- | ----- | --------------------------------------------------------- | ----------------- |
| `base`      | `<every setting at its default; list the defaults that matter>`   | `<n>` | `<n>` (split for wall-clock time: `<rule for the split>`) | `<run parameter>` |
| `<variant>` | `<setting> = <value>` (`<tenant-wide / stage-wide>`, step `<id>`) | `<n>` | 1                                                         | `<run parameter>` |

## Settings a test switches itself

These cases stay in their profile and run in an exclusive tail or a flag window: open, wait until the value
has arrived, run only these cases, close, read back.

| Window   | Setting and value | Arrives after | Cases   | Runs in stage    | Restored by         | Read-back check                  |
| -------- | ----------------- | ------------- | ------- | ---------------- | ------------------- | -------------------------------- |
| `<name>` | `<key> = <value>` | `<n>` min     | `<ids>` | `<tails / last>` | `<step or case id>` | `<what is read, expected value>` |

Check before adding a key: the client really loads it under this name and group. A key the client never
reads makes the case fail for nothing.

## Version-specific cases

| Case   | Needs                        | On another version                          |
| ------ | ---------------------------- | ------------------------------------------- |
| `<id>` | `<product version or range>` | skipped with the reason "needs `<version>`" |

Never emulate another version with a stub.

## Cases outside every profile

| Case   | Reason                                                                                    | State in the batch                                 |
| ------ | ----------------------------------------------------------------------------------------- | -------------------------------------------------- |
| `<id>` | `<companion client not proven in CI / external system / retired / blocked by gap <G-nn>>` | `<NOT-AUTOMATABLE / NEEDS-OPS / BLOCKED-<reason>>` |

## Cost of this layout

| Environments per run | Quota needed                 | Clone time                | Cost per run                                          |
| -------------------- | ---------------------------- | ------------------------- | ----------------------------------------------------- |
| `<n>`                | `<n>` (today's quota: `<n>`) | `<min>` each, in parallel | `<n environments × days × price per environment-day>` |

## Decisions

- `<date>` — `<decision, who decided, what it replaced>`
