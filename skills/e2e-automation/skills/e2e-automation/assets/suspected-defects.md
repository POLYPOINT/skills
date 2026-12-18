<!-- Template for analysis/synthesis/suspected-defects.md: every defect suspected from reading code or documentation, with the scenario that will confirm or clear it. Filled by the synthesis agent; kept current by the orchestrator. -->

# Suspected defects — <effort name>

These are hypotheses from reading code at commit <commit>. None is confirmed until its scenario has
run or a person who knows the product has answered.

- **Type:** SEC = security or authorisation, PRIV = privacy, FUNC = functional, DOC = documentation,
  ENV = environment or tooling (not the product).
- **Sev:** H / M / L, from impact × likelihood.
- **Origin:** the area and the id in the area's files.

## 1. Security and privacy

| id      | type          | sev     | origin      | suspicion                                            | evidence                           | confirmed or cleared by | state                                               |
| ------- | ------------- | ------- | ----------- | ---------------------------------------------------- | ---------------------------------- | ----------------------- | --------------------------------------------------- |
| SD-<nn> | <SEC or PRIV> | <H/M/L> | <area · id> | <what could go wrong, in one or two plain sentences> | `<file>:<lines>`; `<file>:<lines>` | <scenario id>           | <open / held / drafted / filed <ticket> / declined> |

## 2. Functional

| id  | type | sev | origin | suspicion | evidence | confirmed or cleared by | state |
| --- | ---- | --- | ------ | --------- | -------- | ----------------------- | ----- |

## 3. Documentation, environment and tooling

| id  | type | sev | origin | suspicion | evidence | confirmed or cleared by | state |
| --- | ---- | --- | ------ | --------- | -------- | ----------------------- | ----- |

## 4. Not defects (recorded so nobody files them again)

| id      | what looked wrong | why it is not a defect                                                                       | checked by           | when   |
| ------- | ----------------- | -------------------------------------------------------------------------------------------- | -------------------- | ------ |
| ND-<nn> | <the alarm>       | <by design (decision of <who>) / accepted risk on internal stages / not reproduced in <run>> | <role, agent or run> | <date> |
