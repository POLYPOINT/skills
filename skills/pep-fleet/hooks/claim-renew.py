#!/usr/bin/env python3
"""PostToolUse hook: renew the lease of the claim whose worktree the session works in, and end the claim a
`claim.py release` released.

A claim's lease lasts four hours. After a tool call in a task worktree fleet_take_task made, the hook asks the
broker to renew that claim once two hours or less of the lease are left, as the fleet's own hook does. The mtime of
claims/<n>.renew in the state directory is when the next renewal is due. Before the call the hook moves it ten
minutes ahead under a lock, so tool calls that end together renew once and a failed renewal is tried again ten
minutes later, not at every call.

A renewal also moves the end of the claim's window in the usage state to the lease's new end (lib/usage.py), so a
claim that lapses later is reported up to there. No renewal moves it past a release noted on the window, and a claim
whose window a release ended is not renewed.

After a Bash call whose `claim.py release` printed claim.py's line that it released #<n>, or found no claim ref of
n to release, the hook ends the claim's window, as the broker did, and the claim's renewals. The window ends at the
time the broker released the claim, which claim.py prints on the line before, but no later than the hook's clock;
with an older broker, which prints no time, at the hook's clock after the call. The lines name the issue, so the
session may work anywhere. A release whose output the session does not get back, sent to /dev/null or run in the
background, is missed: its window runs to a later fleet_release or the lease's end. The end waits for a renewal in
flight and for a fleet_take_task writing the claim's record, so the record stays stopped.

A refusal (the claim is no longer this person's, or its issue stopped the work) ends the renewals and tells the
session once. The hook never blocks a tool call: it exits 0 whatever happens.
"""

import fcntl
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "lib"))

import pepfleet  # noqa: E402
import usage  # noqa: E402

RETRY = 10 * 60
TIMEOUT = 20
REFUSED = ("The broker refused to renew the claim on #{issue}: {why}. Before you go on, read \"When the claim is "
           "taken\" and \"Exit codes\" in the checkout's _fleet/skills/planning/claims.md.")
RELEASE = re.compile(r"\bclaim\.py\b.*\brelease\b", re.S)
# claim.py's last line after a release through the broker, which adds who goes on with an open issue, or after a
# release of no claim ref, which ends the broker's window too.
RELEASED = re.compile(r"#(\d+): (?:released(?:\. .+)?|there is no claim ref, nothing to release)")
# claim.py's line before that one, with the time the broker ended the claim's window at, as RFC 3339 in UTC.
RELEASED_AT = re.compile(r"#(\d+): the lend broker released the claim at (\S+)")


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
        current = pepfleet.read_claim(issue)
        if current is not None and current.get("stopped"):
            return None  # a claim.py release noted since the record was read
        ended = usage.released(issue, usage.started_at(current or record))
        if ended is not None:  # the broker renews no window after its release
            if current is not None:
                pepfleet.write_claim({**current, "stopped": f"released at {ended}"})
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


def released(event: dict, now: float) -> dict:
    """The issues whose claims a Bash call's `claim.py release` released, by the line claim.py printed for each, and
    the time each claim's window ends at: the broker's release time claim.py printed for the issue, else now."""
    given = event.get("tool_input")
    command = given.get("command") if isinstance(given, dict) else None
    if not isinstance(command, str) or not RELEASE.search(command):
        return {}
    response = event.get("tool_response")
    stdout = response.get("stdout") if isinstance(response, dict) else response
    if not isinstance(stdout, str):
        return {}
    lines = [line.strip() for line in stdout.splitlines()]
    issues = {int(match[1]) for match in map(RELEASED.fullmatch, lines) if match}
    ends = dict.fromkeys(issues, now)
    for match in map(RELEASED_AT.fullmatch, lines):
        issue = int(match[1]) if match else None
        if issue not in ends:
            continue
        try:
            # The earliest, as a second release in the call ended nothing; no later than now, as the hook runs
            # after the release and a broker clock ahead of this one must not move the end later.
            ends[issue] = min(ends[issue], pepfleet.parse_time(match[2]))
        except ValueError:
            pass  # an unreadable time leaves the hook's clock
    return ends


def end(issue: int, at: float) -> None:
    """End the window of the claim on the issue at the time at, and its renewals: the window its record names, else
    the issue's latest one this machine knows that began by then. A record whose window began after at belongs to a
    claim taken again on this machine since the release, which the release did not end."""
    with pepfleet.renew_lock(issue):  # a renewal in flight or a take's record written after this would drop stopped
        record = pepfleet.read_claim(issue)
        claimed_at = usage.started_at(record)
        if claimed_at is not None and pepfleet.parse_time(claimed_at) > at:
            record = claimed_at = None
        if claimed_at is None:
            begun = [window["claimed_at"] for window in usage.windows()
                     if window["issue"] == issue and pepfleet.parse_time(window["claimed_at"]) <= at]
            claimed_at = max(begun, key=pepfleet.parse_time, default=None)
        if claimed_at is not None:
            usage.keep(issue, claimed_at, at, (record or {}).get("worktree"), ending=True)
        if record is not None and not record.get("stopped"):
            pepfleet.write_claim({**record, "stopped": f"claim.py release released it at {pepfleet.stamp(at)}"})


def main(stream) -> None:
    event = json.load(stream)
    if not isinstance(event, dict) or event.get("hook_event_name", "PostToolUse") != "PostToolUse":
        return
    now = time.time()
    for issue, at in released(event, now).items():
        end(issue, at)
    cwd = event.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return
    record = pepfleet.claim_for(cwd)
    if record is None or record.get("stopped"):
        return
    text = renew(record, now)
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))


if __name__ == "__main__":
    try:
        main(sys.stdin)
    except Exception as error:  # never block the tool call
        print(f"pep-fleet claim-renew: {type(error).__name__}: {error}", file=sys.stderr)
    sys.exit(0)
