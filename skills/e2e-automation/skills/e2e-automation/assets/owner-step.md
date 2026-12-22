<!-- One step for the owner: a privileged action the agent must not do itself. The orchestrator writes one file per step under drafts/ and waits; the owner runs it in their own terminal and pastes back one line. -->

# One step for <owner>: <what> on <environment> (about <n> minutes)

**Why.** <What is broken or missing, which cases it blocks, and why the agent cannot do it.>

Checked first: the step cannot be done with rights the environment already gives the agent, because <reason>.

The <privileged> login never passes through the agent: you type it in your own terminal.

1. Open a normal terminal window (not inside the agent session).
2. Paste this block. Every line is short on purpose, so that copying cannot cut it:

   ```
   <command, at most 75 characters per line> \
     <continuation line>
   ```

3. When it asks, type <which credential> yourself.
4. It takes about <n> minutes. The last line should read `<MARKER> 0`.

**Then tell the agent the last line.**

- `<MARKER> 0`: the agent <re-runs …, checks …, continues with …>.
- Anything else: paste the last 10 lines, without any secret. The agent stops and analyses.

**Undo.** <How to revert | "Nothing to undo: the step can be repeated safely.">
