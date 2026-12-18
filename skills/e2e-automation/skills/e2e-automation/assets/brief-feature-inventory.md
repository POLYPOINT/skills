<!-- Role brief for a Phase 1 feature-inventory agent, one per application (Analyst lane). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — feature inventory of <application>

## Goal

One entry per user-visible feature of <application>, built from the code, complete enough that a
scenario's expectations can be written from it without opening the code again.

## Inputs

- Repositories and paths: <paths>, at commit <commit>. Read-only; no builds.
- Id prefix: `<APPLICATION>-<AREA>-<nn>`.
- Cut-off for change activity: <date or release>.
- Covered by other work (one line each, marked "covered elsewhere"): <list or "none">.
- Entry format: `<path to the inventory-entry template>`.

## Method

1. Walk the code the way a request travels: routes → screens → client calls → server endpoints →
   services. Find features without a screen (jobs, inbound interfaces, notifications) through the indexes.
2. Write one entry per feature in the given format. Cite every rule, validation and error code by file
   and line. Mark guesses as guesses. "Not found" is a valid answer.
3. Extract the indexes mechanically into `indexes/`: every server endpoint with file and line; every
   call the client code makes; every feature-flag definition; every versioned call into an external or
   legacy system; the path list per feature.
4. Reconcile: every indexed item must be reachable from an entry. List the leftovers; each becomes an
   entry or a line in `looks-dead.md` with evidence.
5. Count the commits per feature since the cut-off with the path lists. Set three risk bands from the
   distribution; write the cut-off and the band limits into the inventory head; give the reason next
   to each rating.
6. Write the route map: route → screen → feature id. Note which screens a companion client embeds,
   from the code (bridge calls, entry menus).
7. Write the area summary and the top findings for the E2E design.

## Output (write only here)

`analysis/inventory/<application>/`: `inventory.md`, `route-map.md`, `looks-dead.md`, `indexes/`.

## Quality bar

- The indexes reconcile: no endpoint, client call, flag or versioned external call without an entry or
  a "looks dead" line.
- Every entry has all fields; "none" and "not found" are written out, not left empty.
- Existing coverage counts only tests above unit level, with how they are run today.
- No feature is dropped silently because it looks unused.

## Final message

Features per area with high / medium / low; index sizes and the number of leftovers resolved; the
"looks dead" count; the five most important findings for the E2E design; questions; any blocked action.
