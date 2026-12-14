#!/usr/bin/env python3
"""SessionStart hook: the toolchain the checkout pins, active in the session's Bash commands, and in a claim's
worktree the deploymate CLI's broker mode and the donor's own reference checkouts.

When the session starts in the vinculum checkout or in the worktree of a claim this machine holds, the hook asks
mise there for the toolchain and appends export lines to $CLAUDE_ENV_FILE, which Claude Code sources before each
Bash command: the variables `mise env --json` gives, such as JAVA_HOME, and the tools' bin directories of
`mise bin-paths` put in front of PATH. PATH itself is not written down, since the PATH this process sees can be
shorter than the one the Bash commands get. A line the file holds already is not written again.

In a claim's worktree, found as the gh shim finds it, after `git worktree move` too (pepfleet.claim_at), it first
exports what the deploymate CLI's broker mode reads: DEPLOYMATE_BROKER_URL, the broker; DEPLOYMATE_ISSUE, the
claim's issue; DEPLOYMATE_SSH_KEY, the claim's private key, whose .pub half the CLI sends on create;
DEPLOYMATE_SESSION, the claim's session. Then REFERENCE_REPO_<NAME> for each reference checkout of the donor's own
that fleet_setup recorded, which the checkout's tools read in place of ~/repos/<repo>. The checkout gets none of them.

Anywhere else the hook does nothing. It never blocks the session: a failure is one line on stderr, and it exits 0.
Finding the broker searches the tailnet only when no search found it before, as fleet_take_task's did; that search,
up to 23 s, and mise's two calls of up to TIMEOUT each stay within the 90 s hooks.json gives the hook.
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


def fleet_root(cwd: str, record: dict | None) -> str | None:
    """The worktree of the claim record cwd lies in, else the checkout that holds cwd."""
    if record is not None:
        return record["worktree"]
    checkout = os.path.realpath(pepfleet.checkout_path())
    return checkout if pepfleet.within(cwd, checkout) else None


def broker_mode(record: dict) -> tuple:
    """(the export lines of the deploymate CLI's broker mode for the claim, the reason for each it leaves out)."""
    issue = record["issue"]
    lines = [f"export DEPLOYMATE_ISSUE={issue}",
             f"export DEPLOYMATE_SSH_KEY={shlex.quote(str(pepfleet.key_file(issue)))}"]
    missing = []
    session = record.get("session")
    if isinstance(session, str) and session:
        lines.append(f"export DEPLOYMATE_SESSION={shlex.quote(session)}")
    else:
        missing.append(f"the claim on #{issue} names no session, so DEPLOYMATE_SESSION is not set")
    try:
        lines.append(f"export DEPLOYMATE_BROKER_URL={shlex.quote(pepfleet.broker_url())}")
    except pepfleet.FleetError as error:
        missing.append(f"no broker, so DEPLOYMATE_BROKER_URL is not set: {error}")
    return lines, missing


def references() -> tuple:
    """(an export line of REFERENCE_REPO_<NAME> for each reference checkout fleet_setup recorded, the reason for each
    it leaves out). One no longer a git checkout is left out, by the test the checkout's tools apply: with the
    variable unset they read ~/repos/<repo>, with it naming no checkout they stop."""
    lines, missing = [], []
    for name, path in sorted(tools.recorded_references().items()):
        variable = tools.reference_variable(name)
        if os.path.exists(os.path.join(path, ".git")):
            lines.append(f"export {variable}={shlex.quote(path)}")
        else:
            missing.append(f"{path}, the {name} checkout fleet_setup recorded, is no git checkout, so {variable} is "
                           f"not set: {tools.FORGET}")
    return lines, missing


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
    problems = []
    try:
        issue = pepfleet.claim_at(cwd)  # as the gh shim finds it, also where `git worktree move` took it
    except OSError as error:
        issue = None
        problems.append(f"no broker mode: git cannot read the config of {cwd}: {error}")
    claim = pepfleet.read_claim(issue) if issue is not None else None
    if claim is not None:
        lines, missing = broker_mode(claim)
        checkouts, stale = references()
        problems.extend(missing + stale)
        append(env_file, lines + checkouts)
    root = fleet_root(cwd, pepfleet.claim_for(cwd))
    if root is not None and os.path.isdir(root):
        try:
            append(env_file, exports(root))
        except pepfleet.FleetError as error:
            problems.append(str(error))
    if problems:
        raise pepfleet.FleetError("; ".join(problems))


if __name__ == "__main__":
    try:
        main(sys.stdin)
    except Exception as error:  # never block the session
        why = str(error) if isinstance(error, pepfleet.FleetError) else f"{type(error).__name__}: {error}"
        print(f"pep-fleet toolchain: {' '.join(why.split())}", file=sys.stderr)
    sys.exit(0)
