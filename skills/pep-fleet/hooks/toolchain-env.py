#!/usr/bin/env python3
"""SessionStart hook: the toolchain the checkout pins, active in the session's Bash commands.

When the session starts in the vinculum checkout or in the worktree of a claim this machine holds, the hook asks
mise there for the toolchain and appends export lines to $CLAUDE_ENV_FILE, which Claude Code sources before each
Bash command: the variables `mise env --json` gives, such as JAVA_HOME, and the tools' bin directories of
`mise bin-paths` put in front of PATH. PATH itself is not written down, since the PATH this process sees can be
shorter than the one the Bash commands get. A line the file holds already is not written again.

Anywhere else the hook does nothing. It never blocks the session: a failure is one line on stderr, and it exits 0.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "lib"))

import pepfleet  # noqa: E402
import tools  # noqa: E402

TIMEOUT = 20
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def fleet_root(cwd: str) -> str | None:
    """The claim's worktree or the checkout that holds cwd."""
    record = pepfleet.claim_for(cwd)
    if record is not None:
        return record["worktree"]
    checkout = os.path.realpath(pepfleet.checkout_path())
    return checkout if pepfleet.within(cwd, checkout) else None


def exports(root: str) -> list:
    """The export lines of the toolchain mise resolves in root."""
    mise = tools.mise_cli()
    if mise is None:
        raise pepfleet.FleetError("mise is not installed: run fleet_setup")
    results = [pepfleet.run([mise, *args], cwd=root, timeout=TIMEOUT, extra_path=tools.brew_bins())
               for args in (["env", "--json"], ["bin-paths"])]
    for result in results:
        if result.returncode:
            raise pepfleet.FleetError(tools.mise_failure(result))
    variables = pepfleet.json_or_none(results[0].stdout.encode())
    if not isinstance(variables, dict):
        raise pepfleet.FleetError("mise env --json printed no variables")
    lines = [f"export {name}={shlex.quote(value)}" for name, value in variables.items()
             if name != "PATH" and NAME.fullmatch(name) and isinstance(value, str)]
    bins = [line.strip() for line in results[1].stdout.splitlines() if line.strip()]
    if bins:
        lines.append(f"export PATH={shlex.quote(os.pathsep.join(bins) + os.pathsep)}\"$PATH\"")
    return lines


def append(path: str, lines: list) -> None:
    try:
        with open(path) as stream:
            held = stream.read()
    except FileNotFoundError:
        held = ""
    new = [line for line in lines if line not in held.splitlines()]
    if new:
        # Created for its owner alone: mise env passes on what a config's [env] loads, a token among them.
        with open(os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a") as stream:
            stream.write(("\n" if held and not held.endswith("\n") else "") + "".join(f"{line}\n" for line in new))


def main(stream) -> None:
    event = json.load(stream)
    if not isinstance(event, dict) or event.get("hook_event_name", "SessionStart") != "SessionStart":
        return
    cwd, env_file = event.get("cwd"), os.environ.get("CLAUDE_ENV_FILE")
    if not (isinstance(cwd, str) and cwd and env_file):
        return
    root = fleet_root(cwd)
    if root is not None and os.path.isdir(root):
        append(env_file, exports(root))


if __name__ == "__main__":
    try:
        main(sys.stdin)
    except Exception as error:  # never block the session
        why = str(error) if isinstance(error, pepfleet.FleetError) else f"{type(error).__name__}: {error}"
        print(f"pep-fleet toolchain: {' '.join(why.split())}", file=sys.stderr)
    sys.exit(0)
