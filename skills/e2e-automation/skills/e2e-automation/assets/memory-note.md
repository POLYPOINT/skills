<!-- The pointer note `e2e-automation-<project>` in the agent's memory. The orchestrator writes it at setup and updates it when the owner makes a standing decision. It points to the state; it is not the state. Delete this comment: the real note starts with the front matter. -->

---

name: e2e-automation-<project>
description: <project> E2E automation — where the E2E root is, how to resume, the owner's standing decisions
---

E2E root: `<path>` (repository <name>, work branch <branch>). Profile: `<e2e-root>/profile.md`.
State lives there: `PLAN.md` (ledger, resume point) and `HANDOVER.md` (newest state on top).
Resume with: "Resume the E2E automation of <project> from <e2e-root>/HANDOVER.md."
Lanes and rules come from the skill file. Resume from written state; no live probes before a concrete step needs one.

Standing decisions of the owner (each with its date and its reason):

- Standing OKs: <exact scope of each, or "none">.
- Ruled out of scope: <what> — <why>.
- Talking about cases: `<tool id> (<case key>, <short title>)`; links to the tool only for <who>.
- Tickets: <project, sprint or backlog, label>; plain language; filed only after approval.
- Runs: <for example: any weekday must work; not inside the stage's deployment window; results are sent to the
  tool only after a run without seed or environment reds>.
- Usage limit: pause and resume, never downgrade a lane.
- <further decision> — why: <the owner's reason> — how to apply: <…>.

Never store here: secrets, run results, or state that belongs in the E2E root.
