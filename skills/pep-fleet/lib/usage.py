"""The Claude usage of each claim's sessions, summed from Claude Code's transcripts and reported to the broker.

The broker keeps a window for each claim, from the claimed_at of its claim answer to the release or the end of the
lease, and takes a usage report on it, which a later report on the same window replaces. usage.json in the state
directory keeps each window this machine knows, keyed by issue and claimed_at, and outlives the claim's record:

    issue, claimed_at   the window, as the broker's claim answer named it
    worktree            the claim's worktree
    until               the window's end as this machine knows it: the lease's end claim.py named, or the earliest
                        release in released, whichever came first
    released            the times of the releases this machine noted, earliest first: by fleet_release, by a
                        `claim.py release` the hook saw, or by a fleet_take_task that failed after its claim
    reported_until      the until of the span the broker took a report on
    reported_at         when it took it
    refused             the broker's refusal of a report, which sending it again would not change
    error               why the last report did not reach the broker
    sent                the first report sent on the span and that span's until

A window is due once its until has passed and the broker has neither taken nor refused a report on that span. A
report sent again on the same span is the first one unchanged: the broker may have taken it, and Claude Code may
have deleted transcripts since. A renew after a lapse moves until, and the longer span is summed and reported again.
A report sent before the window had a worktree summed no session, as at a fleet_release that came before
fleet_take_task noted its window, so the keep that gives the window its worktree makes it due again.
The broker renews no window after its release, so a renew answer noted after a release came before it: it moves
until no later than the earliest release, in whichever order the two are noted. A claim answer naming the window to
a request sent after a release was noted shows that release ended another window, as when the hook of a `claim.py
release` runs after a later claim's take: fleet_take_task's keep then drops each release noted before its request
and keeps those noted after it, and until moves to the lease's end or to the earliest release kept.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import time
from pathlib import Path

import pepfleet
from pepfleet import BrokerError, FleetError, parse_time

# claim.py's LEASE: no claim or renew writes a lease that ends later.
LEASE = 4 * 3600
REPORT_SECONDS = 30
# A window reported or refused this long before leaves the state, as Claude Code's transcripts do by default.
KEEP_SECONDS = 30 * 86400
# The broker's usageModel. Claude Code also writes "<synthetic>", with no usage, for an answer no model gave.
MODEL = re.compile(r"claude-[a-z0-9][a-z0-9.-]{0,56}")
# The broker's leaseUntil, read off claim.py's last line in a claim or renew answer.
LEASE_LINE = re.compile(r"#(\d+): .*?(?:lease until|left, until) (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)(?:;|$)")
FIELDS = ("input", "output", "cache_read", "cache_write_5m", "cache_write_1h")


# --- the transcripts -------------------------------------------------------------------------------------------

def projects_dir() -> Path:
    """Where Claude Code writes its transcripts: projects/<start directory, encoded>/<session>.jsonl, and a
    subagent's in <session>/subagents/."""
    return Path(os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude")) / "projects"


def tally(worktree: str | None, start: float, end: float) -> dict:
    """The usage of the sessions that began in the worktree, from start to end: the number of sessions, the first
    and last message's time, and per model the tokens under the report's names.

    A session counts with all its messages and its subagents' wherever they work, by the directory its transcript
    names first. The project directory's name is no help: it encodes every character but letters and digits as -.
    A transcript last written before start holds no message of the span, so it is not read."""
    models, sessions, seen = {}, set(), set()
    first = last = None
    projects = projects_dir()
    began = {}
    for pattern in ("*/*.jsonl", "*/*/subagents/*.jsonl"):
        for path in sorted(projects.glob(pattern) if worktree else ()):
            try:
                if path.stat().st_mtime < start:
                    continue
            except OSError:
                continue
            subagent = path.parent.name == "subagents"
            session = path.parent.parent.name if subagent else path.stem
            transcript = path.parents[2] / f"{session}.jsonl" if subagent else path
            if transcript not in began:
                cwd = _first_cwd(transcript)
                if cwd is None and subagent:
                    cwd = _first_cwd(path)
                began[transcript] = cwd is not None and pepfleet.within(cwd, worktree)
            if not began[transcript]:
                continue
            for model, at, counts in _messages(path, start, end, seen):
                sessions.add(session)
                first = at if first is None else min(first, at)
                last = at if last is None else max(last, at)
                held = models.setdefault(model, [0] * len(FIELDS))
                for index, count in enumerate(counts):
                    held[index] += count
    return {"sessions": len(sessions),
            "first_message_at": pepfleet.stamp(first) if sessions else None,
            "last_message_at": pepfleet.stamp(last) if sessions else None,
            "models": {model: dict(zip(FIELDS, counts)) for model, counts in sorted(models.items())}}


def _entries(path: Path, marker: str | None = None):
    """The JSON objects of a transcript, one per line; with marker, only the lines that hold it."""
    try:
        with open(path, encoding="utf-8", errors="replace") as stream:
            for line in stream:
                if marker is not None and marker not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    yield entry
    except OSError:
        return


def _first_cwd(path: Path) -> str | None:
    for entry in _entries(path):
        if isinstance(entry.get("cwd"), str):
            return entry["cwd"]
    return None


def _messages(path: Path, start: float, end: float, seen: set):
    """(model, time, counts) of each assistant message in the span with a usage and a Claude model id. Claude Code
    writes a message once per content block, each with the message's whole usage, so seen keeps the ids counted."""
    for entry in _entries(path, '"assistant"'):
        message = entry.get("message")
        if entry.get("type") != "assistant" or not isinstance(message, dict):
            continue
        usage, model = message.get("usage"), message.get("model")
        if not isinstance(usage, dict) or not isinstance(model, str) or not MODEL.fullmatch(model):
            continue
        try:
            at = parse_time(entry.get("timestamp"))
        except ValueError:
            continue
        if not start <= at <= end:
            continue
        key = message.get("id") if isinstance(message.get("id"), str) else entry.get("uuid")
        if isinstance(key, str):
            if key in seen:
                continue
            seen.add(key)
        yield model, at, _counts(usage)


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _counts(usage: dict) -> tuple:
    split = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    hour = _count(split.get("ephemeral_1h_input_tokens"))
    written = usage.get("cache_creation_input_tokens")
    # A transcript older than the 1-hour cache names no split: a write it does not name as 1-hour is 5-minute.
    five = max(_count(written) - hour, 0) if written is not None else _count(split.get("ephemeral_5m_input_tokens"))
    return (_count(usage.get("input_tokens")), _count(usage.get("output_tokens")),
            _count(usage.get("cache_read_input_tokens")), five, hour)


# --- the windows -----------------------------------------------------------------------------------------------

def _state() -> Path:
    return pepfleet.state_dir() / "usage.json"


@contextlib.contextmanager
def _lock(name: str):
    fd = os.open(pepfleet.state_dir() / name, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _readable(window) -> bool:
    if not isinstance(window, dict) or not isinstance(window.get("issue"), int):
        return False
    try:
        parse_time(window.get("claimed_at"))
        parse_time(window.get("until"))
    except ValueError:
        return False
    return True


def windows() -> list:
    value = pepfleet.read_json(_state())
    listed = value.get("windows") if isinstance(value, dict) else None
    return [window for window in listed or [] if _readable(window)]


def _settled(window: dict) -> bool:
    return bool(window.get("refused")) or window.get("reported_until") == window["until"]


def _change(edit) -> None:
    """Edit the windows and save them, under a lock: the hook and every MCP server on the machine write them."""
    with _lock("usage.lock"):
        found = windows()
        edit(found)
        old = time.time() - KEEP_SECONDS
        kept = [window for window in found if not (_settled(window) and parse_time(window["until"]) < old)]
        pepfleet.write_json(_state(), {"windows": kept})


def started_at(answer) -> str | None:
    """The claimed_at a claim answer or a claim record names; None where the broker keeps no window."""
    value = answer.get("claimed_at") if isinstance(answer, dict) else None
    try:
        parse_time(value)
    except ValueError:
        return None
    return value


def lease_end(message, issue: int, now: float) -> float:
    """The lease's end that claim.py's line names, as the broker reads it; LEASE from now for a line naming none."""
    match = LEASE_LINE.match(message) if isinstance(message, str) else None
    if match and match[1] == str(issue):
        return parse_time(match[2])
    return now + LEASE


def claimed(issue: int, answer: dict, worktree: str | None = None, asked: float | None = None) -> str | None:
    """Keep the window that a claim or renew answer names, until the lease's end its message names; its
    claimed_at. asked is when a claim request was sent, as keep takes it."""
    claimed_at = started_at(answer)
    if claimed_at is not None:
        keep(issue, claimed_at, lease_end(answer.get("message"), issue, time.time()), worktree, asked=asked)
    return claimed_at


def keep(issue: int, claimed_at: str, until: float, worktree: str | None = None, ending: bool = False,
         asked: float | None = None) -> None:
    """Note a window with its end, and its worktree when given. A window the issue began earlier ended by the time
    this one began, since the broker begins one only after the last one's release or lapse. An ending adds a release
    at until to the window's: it moves no end it knows later, as the broker's window ends at the lease's end or the
    release, whichever comes first, and no later keep moves the end past the earliest release. A keep whose claim
    request went out at asked drops the releases noted before then, as the broker renewed the window, so they ended
    another one; the earliest release noted after asked still ends it."""
    begun = parse_time(claimed_at)

    def edit(found: list) -> None:
        window = None
        for other in found:
            if other["issue"] != issue:
                continue
            if other["claimed_at"] == claimed_at:
                window = other
            elif parse_time(other["claimed_at"]) < begun < parse_time(other["until"]):
                other["until"] = claimed_at
        if window is None:
            window = {"issue": issue, "claimed_at": claimed_at, "worktree": None, "until": None,
                      "reported_until": None, "reported_at": None, "refused": None, "error": None, "released": []}
            found.append(window)
        end, releases = until, _releases(window)
        if ending:
            releases.append(until)
            if window["until"]:
                end = min(end, parse_time(window["until"]))
        else:
            if asked is not None:  # released is in whole seconds: a release noted in second s came before s + 1
                releases = [release for release in releases if release + 1 > asked]
            if releases:
                end = min(end, min(releases))
        window["released"] = sorted({pepfleet.stamp(release) for release in releases})
        window["until"] = pepfleet.stamp(end)
        if worktree and not window.get("worktree"):  # a report on the window so far summed no session
            window.update(reported_until=None, reported_at=None, sent=None, error=None)
        if worktree:
            window["worktree"] = str(worktree)

    _change(edit)


def _releases(window: dict) -> list:
    """The times of the releases noted on the window; none for a value this version cannot read."""
    listed = window.get("released")
    releases = []
    for value in listed if isinstance(listed, list) else ():
        with contextlib.suppress(ValueError):
            releases.append(parse_time(value))
    return releases


def released(issue: int, claimed_at: str | None) -> str | None:
    """When the earliest release this machine noted on the window ended it; None for a window no release ended, or
    none at all."""
    releases = [release for window in windows() if window["issue"] == issue and window["claimed_at"] == claimed_at
                for release in _releases(window)]
    return pepfleet.stamp(min(releases)) if releases else None


def pending() -> list:
    """The windows that ended without a report the broker took or refused."""
    now = time.time()
    return [window for window in windows() if parse_time(window["until"]) <= now and not _settled(window)]


# --- the reports -----------------------------------------------------------------------------------------------

def report(issue: int, claimed_at: str) -> str:
    """Send the usage of the window's span to the broker; how it went, in one line. One report is sent at a time,
    so a report on a span a release just lengthened reaches the broker after one on the shorter span."""
    with _lock("report.lock"):
        window = next((window for window in windows()
                       if window["issue"] == issue and window["claimed_at"] == claimed_at), None)
        if window is None:
            return f"not reported: this machine knows no window of #{issue} from {claimed_at}"
        if window.get("refused"):
            return f"not reported: the broker refused the report, and it is not sent again: {window['refused']}"
        until = window["until"]
        if window.get("reported_until") == until:
            return f"reported already, up to {until}"
        if parse_time(until) > time.time():
            # A renewal since the start chose the window: a report now would mark a span not yet over as reported.
            return f"not reported yet: the claim was renewed, and its window runs until {until}"
        sent = window.get("sent")
        if isinstance(sent, dict) and sent.get("until") == until and isinstance(sent.get("body"), dict):
            body = sent["body"]
        else:
            body = {"claimed_at": claimed_at,
                    **tally(window.get("worktree"), parse_time(claimed_at), parse_time(until))}
            _keep_sent(issue, claimed_at, until, body)
        try:
            pepfleet.request("POST", f"/v1/donor/claims/{issue}/usage", body=json.dumps(body).encode(),
                             content_type="application/json", timeout=REPORT_SECONDS)
        except BrokerError as error:
            if error.status in (400, 403):
                _settle(issue, claimed_at, until, body, refused=str(error))
                return f"not reported: the broker refused the report, and it is not sent again: {error}"
            failure = str(error)
        except FleetError as error:
            failure = str(error)
        else:
            _settle(issue, claimed_at, until, body, reported=True)
            return _told(body)
        _settle(issue, claimed_at, until, body, error=failure)
        return f"not reported yet: {failure}. The next start of a pep-fleet MCP server sends it again."


def _keep_sent(issue: int, claimed_at: str, until: str, body: dict) -> None:
    """Keep the report about to be sent on the span up to until, before the broker can take it."""

    def edit(found: list) -> None:
        for window in found:
            if window["issue"] == issue and window["claimed_at"] == claimed_at and window["until"] == until:
                window["sent"] = {"until": until, "body": body}

    _change(edit)


def _settle(issue: int, claimed_at: str, until: str, body: dict, reported: bool = False, refused: str | None = None,
            error: str | None = None) -> None:
    """Record how the report body on the span up to until went. A window whose until moved meanwhile, or that a keep
    gave its worktree and so dropped the report it kept as sent, is due again."""

    def edit(found: list) -> None:
        for window in found:
            if window["issue"] != issue or window["claimed_at"] != claimed_at:
                continue
            current = window["until"] == until and window.get("sent") == {"until": until, "body": body}
            if refused:
                window["refused"] = refused
            elif current and reported:
                window.update(reported_until=until, reported_at=pepfleet.stamp(time.time()), error=None)
            elif current:
                window["error"] = error

    _change(edit)


def _told(body: dict) -> str:
    count = body["sessions"]
    if not count:
        return "reported no session: none that began in the worktree wrote a message during the claim"
    return (f"reported {count} session{'' if count == 1 else 's'} from {body['first_message_at']} to "
            f"{body['last_message_at']} on {', '.join(body['models'])}")


def report_ended() -> list:
    """Report every window that ended without a report: a claim whose lease lapsed, or a report that failed. A line
    for each."""
    return [f"#{window['issue']} from {window['claimed_at']}: {report(window['issue'], window['claimed_at'])}"
            for window in pending()]
