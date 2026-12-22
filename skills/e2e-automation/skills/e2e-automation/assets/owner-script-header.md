<!-- Header of a script the owner runs for a change the agent is not allowed to make. The agent writes the script (header first) and reads back afterwards; the owner runs it. Keep the three sub-commands. -->

```sh
#!/bin/sh
# <What is switched>, on <one tenant or environment> only.
# For: <tool id> (<case key>, <short title>), <more cases>.
#
#   <script> read      print the current value; change nothing
#   <script> <change>  set <key> = <value>           (start of the ~<n>-minute window)
#   <script> restore   set <key> = <original value>  (end of the window; always run it)
#
# Undo: `<script> restore`. If that fails: <manual fallback>.
# Needs: <a valid session in <profile> | role <role>>. Prints no secret.
# The change needs about <n> minutes to reach the application (plus a reload).
# Prints the value before and after. Exits 0 only when the read-back shows
# the wanted value.
set -eu
```

Rules for the body:

- Touch exactly one tenant or environment, named in a constant at the top. Refuse production hosts.
- `read` is safe to run at any time. `<change>` and `restore` read back and print old → new.
- Every line stays at or below 75 characters, so that the owner can paste the file without losing text.
- After the owner ran it, verify with `read`, and write the times into the batch's SEED file.
