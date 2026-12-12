"""The usage report of a claim: summed from fixture transcripts, sent at fleet_release, and sent at the MCP server's
next start for a claim that lapsed, that only `claim.py release` released, or whose report failed."""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import unittest
import urllib.parse
import uuid
from pathlib import Path
from unittest import mock

from tests.support import (HOOK, LIB, LOGIN, RELEASED_AT, FakeBroker, FleetCase, ServerProcess, load_script,
                           pepfleet, stamp, usage)

OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"
USAGE = "/v1/donor/claims/7/usage"


def tokens(input=0, output=0, read=0, five=0, hour=0, split=True) -> dict:
    """A message's usage as Claude Code 2.1 writes it; without split as a transcript older than the 1-hour cache."""
    value = {"input_tokens": input, "output_tokens": output, "cache_read_input_tokens": read,
             "cache_creation_input_tokens": five + hour, "service_tier": "standard"}
    if split:
        value["cache_creation"] = {"ephemeral_5m_input_tokens": five, "ephemeral_1h_input_tokens": hour}
    return value


class Session:
    """A session's transcript as Claude Code 2.1 writes it, under projects/<start directory, encoded>/. Times are
    seconds after the claim."""

    def __init__(self, projects: Path, claimed: float, began_in: Path, parent: "Session | None" = None):
        self.claimed = claimed
        self.cwd = str(began_in)
        self.id = parent.id if parent else str(uuid.uuid4())
        if parent:
            self.path = parent.path.parent / parent.id / "subagents" / f"agent-{uuid.uuid4().hex[:17]}.jsonl"
        else:
            project = projects / re.sub(r"[^A-Za-z0-9]", "-", self.cwd)
            self.path = project / f"{self.id}.jsonl"
        # Claude Code's first lines carry no cwd.
        self.entries = [{"type": "queue-operation", "operation": "enqueue", "sessionId": self.id,
                         "timestamp": self.time(-30)}]
        self.prompt(-20)

    def time(self, seconds: float) -> str:
        moment = self.claimed + seconds
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(moment)) + f".{int(moment * 1000) % 1000:03d}Z"

    def entry(self, kind: str, seconds: float, **fields) -> None:
        self.entries.append({"type": kind, "timestamp": self.time(seconds), "sessionId": self.id, "cwd": self.cwd,
                             "uuid": str(uuid.uuid4()), "isSidechain": False, **fields})

    def prompt(self, seconds: float) -> "Session":
        self.entry("user", seconds, message={"role": "user", "content": "go on"})
        return self

    def cd(self, directory: Path) -> "Session":
        self.cwd = str(directory)
        return self

    def reply(self, seconds: float, model: str = OPUS, usage=None, blocks: int = 1) -> "Session":
        """An assistant message, one entry per content block, each with the message's whole usage."""
        message_id = f"msg_{uuid.uuid4().hex[:24]}"
        for block in range(blocks):
            message = {"id": message_id, "model": model, "role": "assistant", "type": "message",
                       "content": [{"type": "text", "text": "done"}]}
            if usage is not None:
                message["usage"] = usage
            self.entry("assistant", seconds + block / 10, message=message)
        return self

    def save(self) -> "Session":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w") as stream:
            for entry in self.entries:
                stream.write(json.dumps(entry) + "\n")
        return self


class UsageCase(FleetCase):
    """Claim 7 taken an hour ago, its worktree, and Claude Code's projects directory in the sandbox."""

    def setUp(self):
        super().setUp()
        self.claimed = int(time.time()) - 3600
        self.claimed_at = stamp(self.claimed)
        self.broker.claimed_at = self.claimed_at
        self.worktree = self.box.root / "repos" / "work-7-tidy-up"
        (self.worktree / "apis").mkdir(parents=True)
        self.projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"

    def session(self, began_in: Path, parent: Session | None = None) -> Session:
        return Session(self.projects, self.claimed, began_in, parent)

    def hold_claim(self, until: float | None = None) -> None:
        """Claim 7 as fleet_take_task leaves it: the broker's claim and window, the record and the window here."""
        self.broker.claims.add(7)
        self.broker.windows[7] = [self.claimed_at]
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree),
                              "claimed_at": self.claimed_at})
        usage.keep(7, self.claimed_at, until or self.claimed + 4 * 3600, str(self.worktree))

    def tally(self, end: float | None = None) -> dict:
        return usage.tally(str(self.worktree), self.claimed, end or time.time())

    def window(self) -> dict:
        found = [window for window in usage.windows() if window["claimed_at"] == self.claimed_at]
        self.assertEqual(len(found), 1, usage.windows())
        return found[0]

    def sent(self) -> list:
        return [json.loads(entry["body"]) for entry in self.broker.seen("POST", USAGE)]

    @contextlib.contextmanager
    def answers_lost(self):
        """The broker takes each usage report, and its answer does not reach the plugin, as at a read timeout."""
        real = pepfleet.http

        def http(method, url, *args, **kwargs):
            answer = real(method, url, *args, **kwargs)
            if method == "POST" and urllib.parse.urlsplit(url).path == USAGE:
                raise socket.timeout("timed out")
            return answer

        with mock.patch.object(pepfleet, "http", http):
            yield


class TallyTest(UsageCase):
    def test_two_sessions_in_the_worktree_add_up_and_count_as_two(self):
        self.session(self.worktree).reply(60.25, usage=tokens(100, 200, 3000, 400, 500)).save()
        self.session(self.worktree / "apis").reply(120, usage=tokens(1, 2, 3, 4, 5)) \
            .reply(1800.5, usage=tokens(10, 20, 30, 40, 50)).save()
        self.assertEqual(self.tally(), {
            "sessions": 2, "first_message_at": stamp(self.claimed + 60), "last_message_at": stamp(self.claimed + 1800),
            "models": {OPUS: {"input": 111, "output": 222, "cache_read": 3033, "cache_write_5m": 444,
                              "cache_write_1h": 555}}})

    def test_a_session_begun_in_another_worktree_or_the_checkout_is_not_counted(self):
        other = self.box.root / "repos" / "work-7-tidy-up-other"
        other.mkdir()
        self.session(other).reply(60, usage=tokens(100)).save()
        self.session(self.box.checkout).reply(60, usage=tokens(100)).save()
        self.session(self.worktree).reply(90, usage=tokens(1)).save()
        tally = self.tally()
        self.assertEqual(tally["sessions"], 1)
        self.assertEqual(tally["models"][OPUS]["input"], 1)

    def test_a_session_counts_by_the_directory_it_began_in_wherever_it_goes(self):
        elsewhere = self.box.root / "repos" / "skills"
        self.session(elsewhere).reply(60, usage=tokens(100)).cd(self.worktree).reply(70, usage=tokens(200)).save()
        self.session(self.worktree).reply(80, usage=tokens(1)).cd(elsewhere).reply(90, usage=tokens(2)).save()
        tally = self.tally()
        self.assertEqual(tally["sessions"], 1)
        self.assertEqual(tally["models"][OPUS]["input"], 3)

    def test_messages_before_the_claim_or_after_the_span_are_not_counted(self):
        self.session(self.worktree).reply(-600, usage=tokens(1000)).reply(-0.5, usage=tokens(100)) \
            .reply(0, usage=tokens(1)).reply(1800, usage=tokens(2)).reply(1801, usage=tokens(10)).save()
        tally = self.tally(end=self.claimed + 1800)
        self.assertEqual(tally["models"][OPUS]["input"], 3)
        self.assertEqual((tally["first_message_at"], tally["last_message_at"]),
                         (self.claimed_at, stamp(self.claimed + 1800)))

    def test_a_model_switch_inside_a_session_counts_per_model(self):
        self.session(self.worktree).reply(60, OPUS, tokens(1, 2, 3, 4, 5)).reply(70, SONNET, tokens(10, 20, 30, 40)) \
            .reply(80, OPUS, tokens(100)).save()
        tally = self.tally()
        self.assertEqual(tally["sessions"], 1)
        self.assertEqual(tally["models"], {
            OPUS: {"input": 101, "output": 2, "cache_read": 3, "cache_write_5m": 4, "cache_write_1h": 5},
            SONNET: {"input": 10, "output": 20, "cache_read": 30, "cache_write_5m": 40, "cache_write_1h": 0}})

    def test_a_message_without_usage_is_not_counted(self):
        self.session(self.worktree).reply(60).save()
        self.assertEqual(self.tally(), {"sessions": 0, "first_message_at": None, "last_message_at": None,
                                        "models": {}})
        self.session(self.worktree).reply(30, usage=tokens(5)).reply(90).save()
        tally = self.tally()
        self.assertEqual((tally["sessions"], tally["last_message_at"]), (1, stamp(self.claimed + 30)))

    def test_an_older_transcript_without_the_1_hour_field_counts_its_cache_writes_as_5_minute(self):
        old = tokens(five=900, split=False)
        partial = {**tokens(five=70), "cache_creation": {"ephemeral_5m_input_tokens": 70}}
        self.session(self.worktree).reply(60, usage=old).reply(70, usage=partial).reply(80, usage=tokens(hour=3)) \
            .save()
        counts = self.tally()["models"][OPUS]
        self.assertEqual((counts["cache_write_5m"], counts["cache_write_1h"]), (970, 3))

    def test_a_message_written_once_per_content_block_counts_once(self):
        self.session(self.worktree).reply(60, usage=tokens(1, 2, 3, 4, 5), blocks=3).save()
        self.assertEqual(self.tally()["models"][OPUS],
                         {"input": 1, "output": 2, "cache_read": 3, "cache_write_5m": 4, "cache_write_1h": 5})

    def test_a_subagent_counts_with_the_session_that_began_in_the_worktree(self):
        elsewhere = self.box.root / "repos" / "skills"
        parent = self.session(self.worktree).reply(60, usage=tokens(1)).save()
        self.session(elsewhere, parent).reply(70, SONNET, tokens(10)).save()
        stranger = self.session(elsewhere).reply(60, usage=tokens(100)).save()
        self.session(self.worktree, stranger).reply(70, usage=tokens(1000)).save()
        tally = self.tally()
        self.assertEqual(tally["sessions"], 1)
        self.assertEqual({model: counts["input"] for model, counts in tally["models"].items()}, {OPUS: 1, SONNET: 10})

    def test_a_model_that_is_no_claude_model_id_is_left_out(self):
        self.session(self.worktree).reply(60, "<synthetic>", tokens()).reply(70, "gpt-5", tokens(100)) \
            .reply(80, "claude-Opus-5", tokens(100)).reply(90, "claude-" + "x" * 58, tokens(100)) \
            .reply(100, "claude-" + "x" * 57, tokens(1)).save()
        self.assertEqual(list(self.tally()["models"]), ["claude-" + "x" * 57])

    def test_a_transcript_last_written_before_the_claim_is_not_read(self):
        path = self.session(self.worktree).reply(60, usage=tokens(1)).save().path
        os.utime(path, (self.claimed - 1, self.claimed - 1))
        self.assertEqual(self.tally()["sessions"], 0)


class ReleaseTest(UsageCase):
    def test_release_sends_counts_and_times_and_nothing_else(self):
        self.hold_claim()
        self.session(self.worktree).reply(60.25, OPUS, tokens(100, 200, 3000, 400, 500)) \
            .reply(900, SONNET, tokens(1, 2, 3, 4, 5)).save()
        other = self.session(self.worktree / "apis").reply(1200, OPUS, tokens(10, 20, 30, 40, 50), blocks=2).save()
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        [request] = self.broker.seen("POST", USAGE)
        self.assertEqual((request["query"], request["content_type"]), ({}, "application/json"))
        self.assertEqual(json.loads(request["body"]), {
            "claimed_at": self.claimed_at,
            "sessions": 2,
            "first_message_at": stamp(self.claimed + 60),
            "last_message_at": stamp(self.claimed + 1200),
            "models": {
                OPUS: {"input": 110, "output": 220, "cache_read": 3030, "cache_write_5m": 440, "cache_write_1h": 550},
                SONNET: {"input": 1, "output": 2, "cache_read": 3, "cache_write_5m": 4, "cache_write_1h": 5}}})
        for private in (str(self.worktree), other.id, "work-7"):
            self.assertNotIn(private.encode(), request["body"])
        self.assertIn(f"usage: reported 2 sessions from {stamp(self.claimed + 60)} to "
                      f"{stamp(self.claimed + 1200)} on {OPUS}, {SONNET}", text)
        window = self.window()
        self.assertEqual(window["reported_until"], window["until"])
        self.assertLessEqual(pepfleet.parse_time(window["until"]), time.time())
        self.assertEqual(usage.pending(), [])

    def test_a_claim_that_spent_nothing_reports_no_session(self):
        self.hold_claim()
        text, _ = self.fleet.call("fleet_release", {"issue": 7})
        self.assertEqual(self.sent(), [{"claimed_at": self.claimed_at, "sessions": 0, "first_message_at": None,
                                        "last_message_at": None, "models": {}}])
        self.assertIn("usage: reported no session", text)

    def test_a_report_the_broker_failed_is_sent_again_at_the_next_start_on_the_same_span(self):
        self.hold_claim()
        self.session(self.worktree).reply(60, usage=tokens(1, 2, 3, 4, 5)).save()
        self.broker.refuse[("POST", USAGE)] = (502, "could not record the report; send it again")
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("usage: not reported yet: could not record the report; send it again (HTTP 502). The next "
                      "start of a pep-fleet MCP server sends it again.", text)
        self.assertIsNone(pepfleet.read_claim(7))
        until = self.window()["until"]
        status, _ = self.fleet.call("fleet_status", {})
        self.assertIn(f"usage reports to send at the next start of a pep-fleet MCP server: #7 from {self.claimed_at} "
                      "(could not record the report; send it again (HTTP 502))", status)
        late = pepfleet.parse_time(until) + 5
        self.session(self.worktree).reply(late - self.claimed, usage=tokens(1000)).save()
        del self.broker.refuse[("POST", USAGE)]
        lines = usage.report_ended()
        self.assertEqual(lines, [f"#7 from {self.claimed_at}: reported 1 session from {stamp(self.claimed + 60)} to "
                                 f"{stamp(self.claimed + 60)} on {OPUS}"])
        first, again = self.sent()
        self.assertEqual(again, first)
        self.assertEqual(self.broker.reports, [(7, first)])
        self.assertEqual(usage.report_ended(), [])
        self.assertEqual(len(self.broker.seen("POST", USAGE)), 2)
        self.assertNotIn("usage reports", self.fleet.call("fleet_status", {})[0])

    def test_a_report_whose_answer_was_lost_is_sent_again_unchanged_once_its_transcripts_are_gone(self):
        self.hold_claim()
        transcript = self.session(self.worktree).reply(60, usage=tokens(1, 2, 3, 4, 5)).save().path
        with self.answers_lost():
            text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("usage: not reported yet: the broker at", text)
        os.unlink(transcript)  # Claude Code's cleanupPeriodDays, before the next start
        [line] = usage.report_ended()
        self.assertEqual(line, f"#7 from {self.claimed_at}: reported 1 session from {stamp(self.claimed + 60)} to "
                               f"{stamp(self.claimed + 60)} on {OPUS}")
        first, again = self.sent()
        self.assertEqual(first["sessions"], 1)
        self.assertEqual(again, first)
        self.assertEqual(self.broker.reports, [(7, first), (7, first)])
        self.assertEqual(usage.pending(), [])

    def test_a_report_whose_answer_was_lost_is_summed_again_once_a_renewal_moved_its_end(self):
        self.hold_claim(until=self.claimed + 1800)
        self.session(self.worktree).reply(60, usage=tokens(1)).reply(2400, usage=tokens(100)).save()
        with self.answers_lost():
            [line] = usage.report_ended()
        self.assertIn("not reported yet: the broker at", line)
        usage.keep(7, self.claimed_at, time.time() + 4 * 3600, str(self.worktree))  # a renew after the lapse
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("usage: reported 1 session", text)
        self.assertEqual([body["models"][OPUS]["input"] for body in self.sent()], [1, 101])
        window = self.window()
        self.assertEqual(window["reported_until"], window["until"])

    def test_a_report_in_flight_when_the_window_gets_its_worktree_leaves_the_window_due(self):
        self.broker.claims.add(7)
        self.broker.windows[7] = [self.claimed_at]
        ended = time.time()
        usage.keep(7, self.claimed_at, ended, ending=True)  # a fleet_release that found no record
        self.session(self.worktree).reply(60, usage=tokens(1)).save()
        held = threading.Event()
        self.broker.hold[("POST", USAGE)] = held
        told = []
        reporting = threading.Thread(target=lambda: told.append(usage.report(7, self.claimed_at)))
        reporting.start()
        deadline = time.time() + 15
        while not self.broker.seen("POST", USAGE):
            self.assertLess(time.time(), deadline)
            time.sleep(0.05)
        usage.keep(7, self.claimed_at, time.time() + 4 * 3600, str(self.worktree))  # fleet_take_task's, meanwhile
        held.set()
        reporting.join(30)
        self.assertEqual(told, ["reported no session: none that began in the worktree wrote a message during the "
                                "claim"])
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at])
        [line] = usage.report_ended()
        self.assertIn(f"#7 from {self.claimed_at}: reported 1 session", line)
        self.assertEqual([body["sessions"] for body in self.sent()], [0, 1])
        usage.keep(7, self.claimed_at, ended + 60, str(self.worktree), ending=True)  # a keep with the same worktree
        usage.keep(7, self.claimed_at, ended + 60, ending=True)  # and one with none
        self.assertEqual(self.window()["reported_until"], stamp(ended))
        self.assertEqual(usage.pending(), [])

    def test_no_broker_keeps_the_report_for_the_next_start(self):
        self.hold_claim(until=self.claimed + 1800)
        self.broker.close()
        [line] = usage.report_ended()
        self.assertIn(f"#7 from {self.claimed_at}: not reported yet: the broker at {self.broker.url} does not answer",
                      line)
        self.assertEqual(len(usage.pending()), 1)

    def test_a_report_the_broker_refuses_is_not_sent_again(self):
        self.hold_claim()
        self.broker.windows[7] = []
        text, _ = self.fleet.call("fleet_release", {"issue": 7})
        self.assertIn(f"usage: not reported: the broker refused the report, and it is not sent again: {LOGIN} took "
                      f"no claim on #7 at {self.claimed_at} through the broker (HTTP 403)", text)
        self.assertEqual(usage.pending(), [])
        self.assertEqual(usage.report_ended(), [])
        self.assertEqual(len(self.broker.seen("POST", USAGE)), 1)

    def test_a_claim_the_broker_keeps_no_window_for_sends_no_report(self):
        self.hold_claim()
        self.broker.keeps_windows = False
        pepfleet.write_claim({**pepfleet.read_claim(7), "claimed_at": None})
        os.unlink(pepfleet.state_dir() / "usage.json")
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("usage: not reported: the broker keeps no window for this claim, as for one taken before it "
                      "kept them, and would refuse a report", text)
        self.assertEqual(self.broker.seen("POST", USAGE), [])
        self.assertEqual(usage.windows(), [])

    def test_a_release_after_the_lease_lapsed_reports_no_later_than_the_lapse(self):
        lapsed = self.claimed + 1800
        self.hold_claim(until=lapsed)
        self.session(self.worktree).reply(60, usage=tokens(1)).reply(2400, usage=tokens(100)).save()
        [line] = usage.report_ended()
        self.assertIn(f"#7 from {self.claimed_at}: reported 1 session", line)
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn(f"usage: reported already, up to {stamp(lapsed)}", text)
        self.assertEqual([body["models"][OPUS]["input"] for body in self.sent()], [1])
        self.assertEqual(self.window()["until"], stamp(lapsed))

    def test_a_release_the_broker_answers_403_still_reports_the_window_it_knows(self):
        self.hold_claim()
        self.broker.claims.discard(7)
        text, _ = self.fleet.call("fleet_release", {"issue": 7})
        self.assertIn("the broker holds no claim of yours on #7", text)
        self.assertEqual(self.sent()[0]["claimed_at"], self.claimed_at)


class ClaimPyReleaseTest(UsageCase):
    """Claim 7 taken three hours ago with its lease to an hour from now, released by the broker for the task skill's
    `claim.py release` an hour ago, and the hook after that Bash call now: a message an hour into the claim counts,
    one half an hour after the broker's release, before the hook's call, does not."""

    def setUp(self):
        super().setUp()
        self.claimed = int(time.time()) - 3 * 3600
        self.claimed_at = stamp(self.claimed)
        self.broker.claimed_at = self.claimed_at
        self.hold_claim()
        self.session(self.worktree).reply(3600, usage=tokens(1)).reply(2.5 * 3600, usage=tokens(100)).save()
        self.released = self.claimed + 2 * 3600
        self.counted = {"claimed_at": self.claimed_at, "sessions": 1, "first_message_at": stamp(self.claimed + 3600),
                        "last_message_at": stamp(self.claimed + 3600),
                        "models": {OPUS: {"input": 1, "output": 0, "cache_read": 0, "cache_write_5m": 0,
                                          "cache_write_1h": 0}}}

    def claim_py_release(self, released_at: str | None) -> None:
        """The broker's release for claim.py, which leaves no claim ref, and the hook after the Bash call: claim.py
        printed the broker's release time, when the broker names it, and its line that it released #7."""
        self.broker.claims.discard(7)
        self.broker.no_ref.add(7)
        lines = [FakeBroker.RELEASED.format(n=7)]
        if released_at is not None:
            lines.insert(0, RELEASED_AT.format(n=7, time=released_at))
        event = {"hook_event_name": "PostToolUse", "session_id": "s", "tool_name": "Bash",
                 "tool_input": {"command": "python3 _fleet/github/claim.py release 7 --session s"},
                 "tool_response": {"stdout": "".join(f"{line}\n" for line in lines), "stderr": ""}}
        load_script(HOOK).main(io.StringIO(json.dumps(event)))

    def test_a_fleet_release_after_it_reports_up_to_the_brokers_release(self):
        self.claim_py_release(stamp(self.released))
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("#7: there is no claim ref, nothing to release", text)
        self.assertEqual(self.sent(), [self.counted])
        self.assertEqual(self.window()["until"], stamp(self.released))

    def test_a_fleet_release_the_broker_refuses_after_it_reports_up_to_the_brokers_release(self):
        self.claim_py_release(stamp(self.released))
        self.broker.refuse[("DELETE", "/v1/donor/claims/7")] = (409, "#7 has no claim ref, so the claim is gone")
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("the broker holds no claim of yours on #7", text)
        self.assertEqual(self.sent(), [self.counted])
        self.assertEqual(self.window()["until"], stamp(self.released))

    def test_without_a_fleet_release_the_next_start_reports_up_to_the_brokers_release(self):
        self.claim_py_release(stamp(self.released))
        self.assertEqual(self.window()["until"], stamp(self.released))
        self.assertEqual(usage.report_ended(), [f"#7 from {self.claimed_at}: reported 1 session from "
                                                f"{stamp(self.claimed + 3600)} to {stamp(self.claimed + 3600)} on "
                                                f"{OPUS}"])
        self.assertEqual(self.sent(), [self.counted])

    def test_an_older_broker_that_names_no_release_time_ends_the_sum_at_the_hooks_clock(self):
        before = int(time.time())
        self.claim_py_release(None)
        self.assertTrue(before <= pepfleet.parse_time(self.window()["until"]) <= time.time(), self.window())
        self.assertEqual(usage.report_ended(), [f"#7 from {self.claimed_at}: reported 1 session from "
                                                f"{stamp(self.claimed + 3600)} to {stamp(self.claimed + 2.5 * 3600)} "
                                                f"on {OPUS}"])
        self.assertEqual(self.sent(), [{**self.counted, "last_message_at": stamp(self.claimed + 2.5 * 3600),
                                        "models": {OPUS: {**self.counted["models"][OPUS], "input": 101}}}])


class WindowTest(UsageCase):
    def test_a_new_window_on_the_issue_ends_the_earlier_one_at_its_start(self):
        self.hold_claim()
        self.session(self.worktree).reply(60, usage=tokens(1)).reply(1900, usage=tokens(10)).save()
        later = stamp(self.claimed + 1800)
        self.broker.windows[7].append(later)
        usage.keep(7, later, self.claimed + 1800 + 4 * 3600, str(self.worktree))
        self.assertEqual(self.window()["until"], later)
        [line] = usage.report_ended()
        self.assertIn(f"#7 from {self.claimed_at}: reported 1 session", line)
        self.assertEqual(self.sent()[0]["models"][OPUS]["input"], 1)

    def test_a_renewal_noted_after_a_release_ends_the_window_no_later_than_the_release(self):
        self.hold_claim()
        released = self.claimed + 1800
        usage.keep(7, self.claimed_at, released, str(self.worktree), ending=True)
        usage.keep(7, self.claimed_at, time.time() + 4 * 3600, str(self.worktree))  # answered before the release
        usage.keep(7, self.claimed_at, released + 600, ending=True)  # fleet_release after claim.py release
        self.assertEqual(self.window()["until"], stamp(released))
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at])
        self.assertEqual(usage.released(7, self.claimed_at), stamp(released))

    def test_a_renewal_after_a_lapse_noted_after_the_release_ends_the_window_at_the_release(self):
        lapsed, released = self.claimed + 1800, self.claimed + 2400
        self.hold_claim(until=lapsed)
        usage.keep(7, self.claimed_at, released, ending=True)
        self.assertEqual(self.window()["until"], stamp(lapsed))
        usage.keep(7, self.claimed_at, time.time() + 4 * 3600)  # the broker renewed after the lapse, then released
        self.assertEqual(self.window()["until"], stamp(released))

    def test_a_claim_asked_for_a_second_after_the_release_was_noted_drops_it_and_one_asked_sooner_keeps_it(self):
        self.hold_claim()
        released = self.claimed + 1800
        usage.keep(7, self.claimed_at, released + 0.9, str(self.worktree), ending=True)  # noted as second released
        lease = stamp(time.time() + 4 * 3600)
        answer = {"claimed_at": self.claimed_at, "message": f"#7: claimed by claude/donor-dev, lease until {lease}"}
        usage.claimed(7, answer, str(self.worktree), asked=released + 0.999)
        self.assertEqual((self.window()["until"], usage.released(7, self.claimed_at)),
                         (stamp(released), stamp(released)))
        usage.claimed(7, answer, str(self.worktree))  # the hook's renewal proves nothing
        self.assertEqual(usage.released(7, self.claimed_at), stamp(released))
        usage.claimed(7, answer, str(self.worktree), asked=released + 1)
        self.assertEqual((self.window()["until"], usage.released(7, self.claimed_at)), (lease, None))

    def test_a_claim_asked_for_between_two_releases_drops_the_one_before_and_ends_the_window_at_the_one_after(self):
        self.hold_claim()
        before, after = self.claimed + 1800, self.claimed + 2400
        usage.keep(7, self.claimed_at, before, str(self.worktree), ending=True)  # a late hook's, of another claim
        usage.keep(7, self.claimed_at, after, str(self.worktree), ending=True)  # while the take made its worktree
        answer = {"claimed_at": self.claimed_at,
                  "message": f"#7: claimed by claude/donor-dev, lease until {stamp(time.time() + 4 * 3600)}"}
        usage.claimed(7, answer, str(self.worktree), asked=before + 1)
        window = self.window()
        self.assertEqual((window["until"], window["released"]), (stamp(after), [stamp(after)]))
        self.assertEqual(usage.released(7, self.claimed_at), stamp(after))

    def test_two_releases_end_the_window_at_the_first_against_a_renewal_noted_after_both(self):
        self.hold_claim()
        first, second = self.claimed + 1800, self.claimed + 2400
        usage.keep(7, self.claimed_at, first, str(self.worktree), ending=True)  # claim.py release, by the hook
        usage.keep(7, self.claimed_at, second, str(self.worktree), ending=True)  # fleet_release, answered 409
        usage.keep(7, self.claimed_at, time.time() + 4 * 3600, str(self.worktree))  # answered before both
        window = self.window()
        self.assertEqual((window["until"], window["released"]), (stamp(first), [stamp(first), stamp(second)]))
        self.assertEqual(usage.released(7, self.claimed_at), stamp(first))

    def test_the_lease_end_is_the_one_claim_pys_line_names(self):
        now = 1_000_000.0
        for line, end in [
                ("#7: claimed by claude/donor-dev, lease until 2026-12-04T16:00:00Z", "2026-12-04T16:00:00Z"),
                ("#7: 3 h 59 min left, until 2026-12-04T18:30:00Z; a renew without a checkpoint flag writes once "
                 "two hours or less are left", "2026-12-04T18:30:00Z"),
                ("#7: renewed, lease until 2026-12-04T18:30:00Z; Stage: pr-open; Next: renew, lease until "
                 "2026-12-04T23:00:00Z", "2026-12-04T18:30:00Z"),
                ("#8: renewed, lease until 2026-12-04T18:30:00Z", stamp(now + 4 * 3600)),
                ("#7: claimed, a parallel claim of this session landed first", stamp(now + 4 * 3600)),
                (None, stamp(now + 4 * 3600))]:
            self.assertEqual(stamp(usage.lease_end(line, 7, now)), end, line)

    def test_writers_in_several_processes_lose_no_window(self):
        until = self.claimed + 4 * 3600
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import usage\n"
                  "for issue in range(int(sys.argv[2]), int(sys.argv[2]) + 10):\n"
                  "    usage.keep(issue, sys.argv[3], float(sys.argv[4]), '/w')\n")
        writers = [subprocess.Popen([sys.executable, "-c", script, str(LIB), str(start), self.claimed_at, str(until)])
                   for start in (100, 200, 300, 400)]
        threads = [threading.Thread(target=usage.keep, args=(issue, self.claimed_at, until))
                   for issue in range(500, 510)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
        self.assertEqual([writer.wait(60) for writer in writers], [0, 0, 0, 0])
        self.assertEqual(len(usage.windows()), 50)


class NextStartTest(UsageCase):
    def test_a_lapsed_claim_is_reported_at_the_next_start_without_holding_up_the_handshake(self):
        self.hold_claim(until=self.claimed + 1800)
        self.session(self.worktree).reply(60, usage=tokens(1, 2, 3, 4, 5)).reply(1700, usage=tokens(10)) \
            .reply(2000, usage=tokens(100)).save()
        held = threading.Event()
        self.broker.hold[("POST", USAGE)] = held
        process = ServerProcess(dict(os.environ))
        self.addCleanup(process.stop)
        deadline = time.time() + 15
        while not self.broker.seen("POST", USAGE):
            self.assertLess(time.time(), deadline, process.log())
            time.sleep(0.05)
        answer = process.ask(1, "initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(answer["result"]["serverInfo"]["name"], "pep-fleet")
        self.assertIsNone(self.window()["reported_until"])
        held.set()
        while self.window()["reported_until"] is None:
            self.assertLess(time.time(), deadline, process.log())
            time.sleep(0.05)
        self.assertEqual(self.sent(), [{
            "claimed_at": self.claimed_at, "sessions": 1, "first_message_at": stamp(self.claimed + 60),
            "last_message_at": stamp(self.claimed + 1700),
            "models": {OPUS: {"input": 11, "output": 2, "cache_read": 3, "cache_write_5m": 4, "cache_write_1h": 5}}}])
        self.assertIsNotNone(pepfleet.read_claim(7))
        self.assertEqual(usage.pending(), [])
        logged = f"usage report on #7 from {self.claimed_at}: reported 1 session"
        while logged not in process.log():
            self.assertLess(time.time(), deadline, process.log())
            time.sleep(0.05)

    def test_a_claim_renewed_after_the_start_chose_it_is_not_reported_while_it_runs(self):
        self.hold_claim(until=self.claimed + 1800)
        self.session(self.worktree).reply(60, usage=tokens(1)).save()
        [due] = usage.pending()
        renewed = time.time() + 4 * 3600
        usage.keep(7, self.claimed_at, renewed, str(self.worktree))  # the hook's renewal, before the report reads
        line = usage.report(due["issue"], due["claimed_at"])
        self.assertEqual(line, f"not reported yet: the claim was renewed, and its window runs until {stamp(renewed)}")
        self.assertEqual(self.sent(), [])
        self.assertIsNone(self.window()["reported_until"])

    def test_a_live_claim_is_not_reported_at_a_start(self):
        self.hold_claim()
        self.assertEqual(usage.report_ended(), [])
        self.assertEqual(self.broker.seen("POST", USAGE), [])


if __name__ == "__main__":
    unittest.main()
