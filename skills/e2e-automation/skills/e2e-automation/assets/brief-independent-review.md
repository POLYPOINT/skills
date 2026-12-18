<!-- Role brief for the single independent reviewer at the end of Phase 2: a fresh Analyst-lane agent that took no part so far. The orchestrator fills the <placeholders>, adds no conclusions of its own, and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — independent review of the prepared E2E analysis

## Goal

Judge the whole package against the code and the legacy pages before the owner decides on it. You took
no part in producing it. Trust nothing because it is written down: re-derive.

## Material

- Plan and scope: `PLAN.md`.
- Sources: `analysis/sources/`. Inventories: `analysis/inventory/`.
- Area analyses: `analysis/areas/`. Synthesis: `analysis/synthesis/`.
- Code at commit <commit>: <paths>.

## Questions to answer

1. **Completeness against practice.** Does the catalogue cover what is really executed today (core
   regression set, round records)? Is every narrowing against today's practice an explicit decision
   with its counter-evidence?
2. **Correctness against the code.** Re-derive from the code, from scratch, at least <15> row verdicts
   and at least <15> scenario expectations. Sample at least <3> legacy pages per area.
3. **Executability.** Can each sampled scenario be run as written: is the data obtainable, the oracle
   reachable, are the steps unambiguous?
4. **Environment safety.** Can any scenario trigger a stage hazard or harm another user of a shared
   stage (real messages to real-looking addresses, wipe or reset endpoints, stage-wide switches)?
5. **Security.** Are the security and privacy suspicions sound? Is anything in the plan itself unsafe?

## Output (write only here)

`analysis/review/findings.md`, with these sections:

1. Verdict in one line: ready / ready after fixes / not ready.
2. Spot-check ledger: what was checked | where in the code | result.
3. Findings, ranked blocker / major / minor / nit. Each one: what is wrong, the evidence, a concrete fix.
4. Answers to the five questions.
5. A numbered list of decisions for the owner: the question, the options, your recommendation.

## Quality bar

- The minimums above are met and visible in the ledger.
- Every finding names a file, a page or a scenario. No general advice.
- You say what you did not check.

## Final message

The verdict; findings per rank; spot-checks done and how many were wrong; the decisions for the owner
in one line each; any blocked action.
