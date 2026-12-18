<!-- Plain-language ticket draft for a product difference. A Builder agent drafts it under drafts/; a second agent confirms the claim in the code; the owner approves the text before anything is filed. -->

## <n>. <Application>: <the symptom in one plain sentence>

Status: draft, not filed. Confirmed in the code by <second agent> on <ref>. Existing ticket: <none found | key>.
Case: <tool id> (<case key>, <short title>), not marked retired.

**What is wrong.** <Two or three sentences for a reader who never saw the analysis: what the user sees, with one
concrete example (who, which day, which value is shown and which is expected).> Cause: <one line naming a file,
when known>.

**What to do.**

- <one or two bullets; a file or class name is fine when it helps>

**Done when.**

- <a checkable outcome>
- <a second one, if needed>

Found by run <run name>. Evidence: <path of the issue screenshot>. Background: <at most one link>.

<!--
Before handing it to the owner, check:
- no internal code from the analysis or the runs (scenario ids, finding numbers, runner notation);
- short: the three blocks fit on one screen;
- a feature story carries no technical detail at all (no class, table, endpoint);
- security-relevant findings go into their own file, not among routine drafts;
- after filing (owner's OK, sprint and label from the profile): write the key into the case and the register.
-->
