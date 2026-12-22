<!-- Role brief for the Phase 1 agent that maps the legacy test documentation (Analyst lane). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — map of the legacy test documentation

## Goal

Show what is tested by hand today, which flows are really executed, and how far each source can be
trusted. You read; you change nothing in the documentation tool.

## Inputs

- Root of the legacy test documentation: <link or id>, read through <how you reach it>.
- Records of past regression rounds: <where they are>; read the last <N> rounds.
- Covered by other work (mark "covered elsewhere", do not analyse): <list or "none">.
- Proposed as out of scope (still map them, and collect the evidence for and against): <list or "none">.

## Method

1. List every node of the tree through the tool's listing interface: id, parent, title, type, last
   change, word count. Do not discover pages by following links.
2. Give every node one class (flow, session record, template, environment, tooling, business
   documentation, findings, container, other), a product area, and an "obsolete candidate" flag with
   the reason.
3. Export every page you read as `pages/<id>.md` with a header: title, id, link, last change.
4. Replace every password, secret, token and PIN by `[redacted]`. Keep login names. List every page
   that held a clear-text secret.
5. Build the flow × session matrix from the round records: which flow was executed in which round,
   with the result where it is recorded.
6. Derive the core regression set (flows executed in most rounds). State the threshold.
7. State the fidelity of every source: complete, lossy (what was lost), or failed. Never read a lossy
   export as "not tested".
8. Extract the environment facts: stages, tenants or accounts, test users by login name, versions.
9. Propose functional areas of comparable effort (pages, words, core flows).

## Output (write only here)

`analysis/sources/`: `tree.tsv`, `pages/<id>.md`, `session-matrix.json`, `sessions.md`, `core-set.md`,
`environments.md`, `areas.md`.

## Quality bar

- Every node has a class. "other" says what the node is.
- No secret in any file you wrote: search your own output before you finish.
- Every statement about practice cites a page id and a round.
- An exclusion you propose comes with the counter-evidence (for example bugs found there in the last round).

## Final message

Nodes per class; pages exported; rounds read and their fidelity; the core set and its threshold; the
proposed areas with their size; ids of pages with clear-text secrets; sources you could not read;
questions for the owner; any blocked action.
