#!/usr/bin/env python3
"""PostToolUse hook: renew the lease of the claim whose worktree the session works in.

A claim's lease lasts four hours. After a tool call in a task worktree fleet_take_task made, the hook asks the
broker to renew that claim once two hours or less of the lease are left, as the fleet's own hook does. The mtime of
claims/<n>.renew in the state directory is when the next renewal is due. Before the call the hook moves it ten
minutes ahead under a lock, so tool calls that end together renew once and a failed renewal is tried again ten
minutes later, not at every call.

A renewal also moves the end of the claim's window in the usage state to the lease's new end (lib/usage.py), so a
claim that lapses later is reported up to there.

A refusal (the claim is no longer this person's, or its issue stopped the work) ends the renewals and tells the
session once. The hook never blocks a tool call: it exits 0 whatever happens.
"""

import fcntl
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "lib"))

import pepfleet  # noqa: E402
import usage  # noqa: E402

RETRY = 10 * 60
TIMEOUT = 20
REFUSED = ("The broker refused to renew the claim on #{issue}: {why}. Before you go on, read \"When the claim is "
           "taken\" and \"Exit codes\" in the checkout's _fleet/skills/planning/claims.md.")


def renew(record: dict, now: float):
    """Renew the claim when due; the text for the session when the broker refused it."""
    issue = record["issue"]
    path = pepfleet.renew_file(issue)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None  # another tool call's hook renews it now
        if os.stat(path).st_mtime > now:
            return None
        os.utime(path, (now + RETRY, now + RETRY))
        try:
            answer = pepfleet.request("PUT", f"/v1/donor/claims/{issue}", timeout=TIMEOUT)
        except pepfleet.BrokerError as error:
            if error.status not in (403, 409):
                return None
            current = pepfleet.read_claim(issue)
            if current is not None:  # a release since the record was read deleted it, and it stays deleted
                pepfleet.write_claim({**current, "stopped": error.message})
            return REFUSED.format(issue=issue, why=error.message.rstrip("."))
        except pepfleet.FleetError:
            return None
        due = time.time() + pepfleet.RENEW_EVERY
        os.utime(path, (due, due))
        claimed_at = usage.claimed(issue, answer, record.get("worktree"))
        current = pepfleet.read_claim(issue)
        if claimed_at and current is not None and current.get("claimed_at") != claimed_at:
            pepfleet.write_claim({**current, "claimed_at": claimed_at})
    return None


def main(stream) -> None:
    event = json.load(stream)
    if not isinstance(event, dict) or event.get("hook_event_name", "PostToolUse") != "PostToolUse":
        return
    cwd = event.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return
    record = pepfleet.claim_for(cwd)
    if record is None or record.get("stopped"):
        return
    text = renew(record, time.time())
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))


if __name__ == "__main__":
    try:
        main(sys.stdin)
    except Exception as error:  # never block the tool call
        print(f"pep-fleet claim-renew: {type(error).__name__}: {error}", file=sys.stderr)
    sys.exit(0)
