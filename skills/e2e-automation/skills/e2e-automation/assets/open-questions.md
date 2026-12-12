<!-- Template for analysis/synthesis/open-questions.md: every open question of the analysis, deduplicated, each with a default. Filled by the synthesis agent; the orchestrator records the decisions. -->

# Open questions — <effort name>

All questions raised by the analysis agents, deduplicated. Each has a recommended default. **Work can
start on the defaults.** The "blocks" column names what stays blocked until a person answers.

## A. <Topic, for example Scope>

| id      | question                                 | raised by                      | recommended default                      | blocks                          |
| ------- | ---------------------------------------- | ------------------------------ | ---------------------------------------- | ------------------------------- |
| OQ-<nn> | <one question, answerable in a sentence> | <agent or file that raised it> | **<the default>.** <why, in a few words> | <scenario ids, a phase, or "—"> |

## B. <Topic, for example Environments and data>

| id  | question | raised by | recommended default | blocks |
| --- | -------- | --------- | ------------------- | ------ |

## Decisions taken

| id      | decision                                              | who            | when   |
| ------- | ----------------------------------------------------- | -------------- | ------ |
| OQ-<nn> | <the answer as given; what was changed because of it> | <role or name> | <date> |

<!--
Published variant for domain experts (Phase 3, closing the loop): one card per question.
  { "id": "<id>", "area": "<area>", "kind": "<question | finding>", "cases": ["<case ids>"],
    "who": ["<owner role>"], "question": "<plain-language question>" }
Each card has an answer box. Store per answer: text, by, at, and the earlier versions.
Next to each answer, show what was done with it (applied, became a ticket, question back).
-->
