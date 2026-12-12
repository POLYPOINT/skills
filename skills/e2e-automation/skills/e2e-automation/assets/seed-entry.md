<!-- One entry of the seed catalogue. Whoever seeds (agent or person) appends one entry per seed, on the day it is first done. Never rewrite other entries; add a dated "Result" or "Changed" line instead. -->

## <date> <time from the clock> — <short name of the seed> (<who: agent name or person>)

- **Id:** `<S-nnn>`
- **Cases:** `<case ids that need it>`; undone by: `<case id, step id, or "nothing">`
- **Layer:** `<a database | b companion client | c identities | d shared-stage records | e flags and settings | f external system | g time-dependent>`
- **What:** `<object and scope>` — `<value before>` → `<value after>`, takes about `<n>` min
- **Script:** `<path and exact call>` | `GAP: done by hand` + `<gap id>` and the exact manual steps
- **Needs first:** `<step ids, locks, or a named window>`
- **Marker:** `<how the created rows are recognised>`
- **Verified:** `<read-back in the layer>` and `<read through the application as which actor>`
- **Facts written:** `<keys>`
- **Undo:** `<script and call>`; fallback `<steps>`; on a fresh environment: `<needed | not needed>`
- **Lifetime:** `<static | per run | order-only>`
- **Runs where:** `<template | clone-env | clone-stage | local>`; profiles `<all | names>`
- **Date rules used:** `<D±n, W±n, M±n.dd, or none>`
- **Conflicts:** `<what must not run meanwhile; other seeds it collides with; real-world effects such as messages>`
- **Result <time>:** `<done | undone | failed>` — `<what the read-back showed>`

<!-- Example (invented):

## <date> 07:22 — messaging switch for the notification cases (agent seed-b3)

- **Id:** S-112
- **Cases:** C-316 (switches on), C-317 (reads); undone by: step U-112 in the same list
- **Layer:** e flags and settings
- **What:** tenant record of env-b3, "send messages" — false → true, about 3 min
- **Script:** seed-catalogue/scripts/31-apply-flag.sh send-messages true
- **Needs first:** P1 (admin session); locks tenant-edit and messaging-window
- **Marker:** none (one field); the state file records the old value
- **Verified:** read of the tenant record; the settings screen as the tenant admin
- **Facts written:** none
- **Undo:** 31-apply-flag.sh send-messages false; fallback: the admin screen; fresh environment: not needed
- **Lifetime:** order-only
- **Runs where:** local, inside an exclusive block; profiles base
- **Date rules used:** none
- **Conflicts:** messaging on this stage is real: nothing else may trigger notifications meanwhile; no seeded person has a phone number
- **Result 07:25:** undone — the switch was true for 15 seconds; read-back false
-->
