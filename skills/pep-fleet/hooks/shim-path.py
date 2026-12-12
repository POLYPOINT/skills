#!/usr/bin/env python3
"""SessionStart hook: put the plugin's shims/ ahead of PATH for the session's Bash commands.

Claude Code appends a plugin's bin/ to PATH after the user's own directories, so a gh there would never come before
Homebrew's. Instead this hook appends an export to the file CLAUDE_ENV_FILE names, which Claude Code sources before
each Bash command. It writes the line once: a resumed, cleared or compacted session starts the hook again.

The hook never blocks the session's start: it exits 0 whatever happens.
"""

import os
import shlex
import sys


def main() -> None:
    target = os.environ.get("CLAUDE_ENV_FILE")
    if not target:
        return
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    line = f'export PATH={shlex.quote(os.path.join(root, "shims"))}:"$PATH"\n'
    try:
        with open(target) as stream:
            text = stream.read()
    except FileNotFoundError:
        text = ""
    if line in text.splitlines(keepends=True):
        return
    # Other hooks append to the file too, the toolchain hook with what mise env loads: created for its owner alone.
    with open(os.open(target, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as stream:
        stream.write(("\n" if text and not text.endswith("\n") else "") + line)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # never block the session's start
        print(f"pep-fleet shim-path: {type(error).__name__}: {error}", file=sys.stderr)
    sys.exit(0)
