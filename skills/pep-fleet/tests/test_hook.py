"""hooks/claim-renew.py: a tool call in a claim's worktree renews the claim through the broker when it is due, and a
`claim.py release` the session ran ends the claim's window and its renewals."""

import fcntl
import json
import os
import threading
import time
import unittest
from unittest import mock

from tests.support import (HOOK, RELEASE, RELEASED_AT, FakeBroker, FleetCase, load_script, pepfleet, run_hook, stamp,
                           usage)


class HookTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.worktree = self.box.root / "repos" / "work-7-tidy-up"
        (self.worktree / "apis").mkdir(parents=True)
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree)})
        self.broker.claims.add(7)
        self.due(-1)

    def due(self, seconds):
        pepfleet.renew_due(7, time.time() + seconds)

    def hook(self, cwd=None, event=None):
        event = event if event is not None else {"hook_event_name": "PostToolUse", "session_id": "s",
                                                 "cwd": str(cwd or self.worktree / "apis"), "tool_name": "Bash"}
        result = run_hook(event)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def renews(self):
        return self.broker.seen("PUT", "/v1/donor/claims/7")

    def ran(self, command, response, cwd=None):
        """The hook after a Bash call of command that answered response."""
        return self.hook(event={"hook_event_name": "PostToolUse", "session_id": "s",
                                "cwd": str(cwd or self.worktree), "tool_name": "Bash",
                                "tool_input": {"command": command}, "tool_response": response})

    def hold_window(self):
        """Claim 7's window from two hours ago to its lease's end two hours from now, as fleet_take_task leaves it."""
        self.claimed_at = stamp(time.time() - 7200)
        pepfleet.write_claim({**pepfleet.read_claim(7), "claimed_at": self.claimed_at})
        usage.keep(7, self.claimed_at, time.time() + 7200, str(self.worktree))

    def until(self, claimed_at=None):
        [window] = [window for window in usage.windows() if window["claimed_at"] == (claimed_at or self.claimed_at)]
        return window["until"]

    def test_a_due_claim_is_renewed_and_due_again_in_two_hours(self):
        result = self.hook()
        self.assertEqual(len(self.renews()), 1)
        self.assertEqual(result.stdout, "")
        due = pepfleet.renew_file(7).stat().st_mtime
        self.assertAlmostEqual(due, time.time() + pepfleet.RENEW_EVERY, delta=60)
        self.hook()
        self.assertEqual(len(self.renews()), 1)

    def test_a_renewal_keeps_the_claims_window_until_the_new_lease(self):
        self.broker.windows[7] = ["2026-12-11T20:30:00Z"]
        self.broker.lease = "2026-12-12T03:00:00Z"
        self.hook()
        self.assertEqual(pepfleet.read_claim(7)["claimed_at"], "2026-12-11T20:30:00Z")
        [window] = usage.windows()
        self.assertEqual({key: window[key] for key in ("issue", "claimed_at", "until", "worktree")},
                         {"issue": 7, "claimed_at": "2026-12-11T20:30:00Z", "until": "2026-12-12T03:00:00Z",
                          "worktree": str(self.worktree)})

    def test_a_claim_not_yet_due_costs_no_call(self):
        self.due(3600)
        self.hook()
        self.assertEqual(self.renews(), [])

    def test_a_directory_outside_every_worktree_costs_no_call(self):
        self.hook(cwd=self.box.root / "repos")
        self.hook(cwd=self.box.root / "repos" / "work-7-tidy-up-other")
        self.assertEqual(self.renews(), [])

    def test_a_refusal_is_told_once_and_ends_the_renewals(self):
        self.broker.claims.discard(7)
        result = self.hook()
        context = json.loads(result.stdout)["hookSpecificOutput"]
        self.assertEqual(context["hookEventName"], "PostToolUse")
        self.assertIn("The broker refused to renew the claim on #7: #7 is not your claim.",
                      context["additionalContext"])
        self.assertEqual(pepfleet.read_claim(7)["stopped"], "#7 is not your claim")
        self.due(-1)
        self.assertEqual(self.hook().stdout, "")
        self.assertEqual(len(self.renews()), 1)
        self.assertEqual(usage.windows(), [])

    def test_a_release_while_the_renewal_is_in_flight_stays_released(self):
        hook = load_script(HOOK)
        record = pepfleet.read_claim(7)
        self.broker.claims.discard(7)
        pepfleet.forget_claim(7)  # the release, after the hook read the record and before the broker refused
        self.assertIn("refused to renew the claim on #7", hook.renew(record, time.time() + 1))
        self.assertIsNone(pepfleet.read_claim(7))

    def test_forgetting_a_claim_waits_for_the_renewal_in_flight(self):
        with open(pepfleet.renew_file(7), "rb") as renewing:
            fcntl.flock(renewing, fcntl.LOCK_EX)
            forget = threading.Thread(target=pepfleet.forget_claim, args=(7,))
            forget.start()
            forget.join(0.5)
            self.assertTrue(forget.is_alive())
            self.assertIsNotNone(pepfleet.read_claim(7))
        forget.join(10)
        self.assertIsNone(pepfleet.read_claim(7))

    def test_a_claim_py_release_ends_the_claims_window_and_its_renewals(self):
        self.hold_window()
        self.broker.claims.discard(7)  # the broker released it for claim.py
        before = int(time.time())
        result = self.ran(RELEASE, {"stdout": FakeBroker.RELEASED.format(n=7) + "\n", "stderr": "",
                                    "interrupted": False})
        after = time.time()
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.renews(), [])
        until = self.until()
        self.assertTrue(before <= pepfleet.parse_time(until) <= after, until)
        self.assertEqual(pepfleet.read_claim(7)["stopped"], f"claim.py release released it at {until}")
        self.assertIn(f"renewing stopped: claim.py release released it at {until}",
                      self.fleet.call("fleet_status", {})[0])
        self.assertEqual(self.hook().stdout, "")
        self.assertEqual(self.renews(), [])
        self.assertEqual(self.until(), until)

    def test_a_claim_py_release_ends_the_claims_window_at_the_brokers_release_time(self):
        self.hold_window()
        self.broker.claims.discard(7)
        released_at = stamp(time.time() - 600)
        self.ran(RELEASE, {"stdout": f"{RELEASED_AT.format(n=7, time=released_at)}\n"
                                     f"{FakeBroker.RELEASED.format(n=7)}\n", "stderr": "", "interrupted": False})
        self.assertEqual(self.until(), released_at)
        self.assertEqual(pepfleet.read_claim(7)["stopped"], f"claim.py release released it at {released_at}")
        self.assertEqual(self.renews(), [])

    def test_a_claim_taken_again_since_the_brokers_release_keeps_its_window_and_its_renewals(self):
        self.hold_window()
        self.due(3600)
        now = int(time.time())
        released_at, taken_at = stamp(now - 600), stamp(now - 300)
        # Another session on this machine took #7 again while the releasing Bash call ran on.
        usage.keep(7, taken_at, now + 4 * 3600, str(self.worktree))
        pepfleet.write_claim({**pepfleet.read_claim(7), "claimed_at": taken_at})
        self.ran(RELEASE, {"stdout": f"{RELEASED_AT.format(n=7, time=released_at)}\n"
                                     f"{FakeBroker.RELEASED.format(n=7)}\n", "stderr": "", "interrupted": False})
        self.assertEqual(self.until(), released_at)
        self.assertEqual(self.until(taken_at), stamp(now + 4 * 3600))
        self.assertNotIn("stopped", pepfleet.read_claim(7))
        self.due(-1)
        self.hook()
        self.assertEqual(len(self.renews()), 1)

    def test_released_ends_each_claim_at_its_brokers_release_time_no_later_than_now_else_at_now(self):
        hook = load_script(HOOK)
        now = pepfleet.parse_time("2026-12-12T16:00:00Z")
        at = RELEASED_AT.format
        released, no_ref = FakeBroker.RELEASED.format, FakeBroker.NO_REF.format
        for lines, ends in [
                ([at(n=7, time="2026-12-12T15:59:00Z"), released(n=7)], {7: now - 60}),
                ([at(n=7, time="2026-12-12T15:59:00.500000000Z"), no_ref(n=7)], {7: now - 59.5}),
                ([released(n=7)], {7: now}),
                ([at(n=7, time="2026-12-12T15:59Z"), released(n=7)], {7: now}),
                ([at(n=7, time="yesterday"), released(n=7)], {7: now}),
                ([at(n=7, time="2026-12-12T16:00:30Z"), released(n=7)], {7: now}),
                ([at(n=8, time="2026-12-12T15:59:00Z"), released(n=7)], {7: now}),
                ([at(n=7, time="2026-12-12T15:59:00Z")], {}),
                ([at(n=7, time="2026-12-12T15:58:00Z"), released(n=7), at(n=8, time="2026-12-12T15:59:00Z"),
                  released(n=8)], {7: now - 120, 8: now - 60}),
                ([at(n=7, time="2026-12-12T15:58:00Z"), released(n=7), at(n=7, time="2026-12-12T15:59:00Z"),
                  no_ref(n=7)], {7: now - 120})]:
            with self.subTest(lines=lines):
                event = {"tool_input": {"command": RELEASE}, "tool_response": {"stdout": "\n".join(lines) + "\n"}}
                self.assertEqual(hook.released(event, now), ends)

    def test_a_release_is_read_off_the_line_wherever_the_session_works_and_from_a_plain_string(self):
        self.hold_window()
        command = f"cd {self.worktree} && {RELEASE} 2>&1 | tail -1"
        self.ran(command, FakeBroker.NO_REF.format(n=7) + "\n", cwd=self.box.checkout)
        self.assertLessEqual(pepfleet.parse_time(self.until()), time.time())
        self.assertIn("stopped", pepfleet.read_claim(7))

    def test_no_release_without_claim_pys_line_that_it_released_a_claim_known_here(self):
        self.hold_window()
        self.due(3600)
        until = self.until()
        refused = "claim.py release: #7 is claimed by claude/other, not donor-dev (HTTP 403)\n"
        for command, response in [
                ("echo '#7: released'", {"stdout": "#7: released\n", "stderr": ""}),
                ("python3 _fleet/github/claim.py renew 7 --session s",
                 {"stdout": "#7: renewed, lease until 2026-12-12T18:00:00Z\n", "stderr": ""}),
                ("python3 _fleet/github/claim.py release 8 --session s", {"stdout": "#8: released\n", "stderr": ""}),
                (RELEASE, {"stdout": "", "stderr": refused}),
                (RELEASE + " 2>&1", {"stdout": refused, "stderr": ""}),
                (RELEASE + " > /dev/null", {"stdout": "", "stderr": ""}),
                (RELEASE, {"stdout": "", "stderr": "#7: released\n"}),
                (RELEASE, None)]:
            with self.subTest(command=command, response=response):
                self.ran(command, response)
                self.assertEqual(self.until(), until)
                self.assertNotIn("stopped", pepfleet.read_claim(7))
        self.assertEqual([window["issue"] for window in usage.windows()], [7])
        self.assertIsNone(pepfleet.read_claim(8))
        self.assertFalse(pepfleet.renew_file(8).exists())

    def test_a_release_without_the_claims_record_ends_the_issues_latest_window(self):
        now = int(time.time())
        earlier, latest = stamp(now - 7 * 3600), stamp(now - 3600)
        usage.keep(7, earlier, now - 3 * 3600, str(self.worktree))
        usage.keep(7, latest, now + 3 * 3600, str(self.worktree))
        pepfleet.forget_claim(7)
        self.ran(RELEASE, {"stdout": "#7: released\n", "stderr": ""})
        self.assertEqual(self.until(earlier), stamp(now - 3 * 3600))
        self.assertLessEqual(pepfleet.parse_time(self.until(latest)), time.time())
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.renew_file(7).exists())

    def test_a_release_waits_for_a_renewal_in_flight_and_its_end_outlasts_the_renewals_lease(self):
        hook = load_script(HOOK)
        self.hold_window()
        released = time.time()
        real, held = fcntl.flock, pepfleet.renew_file(7).stat().st_ino
        waits = threading.Event()

        def flock(fd, operation):
            if threading.current_thread() is ending and os.fstat(fd).st_ino == held:
                waits.set()
            real(fd, operation)

        ending = threading.Thread(target=hook.end, args=(7, released))
        with open(pepfleet.renew_file(7), "rb") as renewing, mock.patch.object(fcntl, "flock", flock):
            real(renewing, fcntl.LOCK_EX)  # the renewal in flight
            ending.start()
            self.assertTrue(waits.wait(10))
            renewed = time.time() + 4 * 3600
            usage.keep(7, self.claimed_at, renewed, str(self.worktree))  # the renewal notes its new lease's end
        ending.join(10)
        self.assertEqual(self.until(), stamp(released))

    def test_a_renewal_that_read_the_record_before_the_release_sends_no_renew(self):
        hook = load_script(HOOK)
        self.hold_window()
        record = pepfleet.read_claim(7)
        hook.end(7, time.time())
        self.assertIsNone(hook.renew(record, time.time()))
        self.assertEqual(self.renews(), [])

    def test_a_claim_whose_window_a_release_ended_is_not_renewed(self):
        self.hold_window()
        released = time.time() - 60
        usage.keep(7, self.claimed_at, released, ending=True)  # a release noted, and the record written after it
        self.assertEqual(self.hook().stdout, "")
        self.assertEqual(self.renews(), [])
        self.assertEqual(pepfleet.read_claim(7)["stopped"], f"released at {stamp(released)}")
        self.assertEqual(self.until(), stamp(released))

    def test_a_broker_that_fails_is_tried_again_ten_minutes_later(self):
        self.broker.refuse[("PUT", "/v1/donor/claims/7")] = (502, "claim.py failed")
        result = self.hook()
        self.assertEqual(result.stdout, "")
        due = pepfleet.renew_file(7).stat().st_mtime
        self.assertAlmostEqual(due, time.time() + 600, delta=60)
        self.assertNotIn("stopped", pepfleet.read_claim(7))

    def test_no_broker_and_no_json_never_block(self):
        self.broker.close()
        self.assertEqual(self.hook().stdout, "")
        self.assertEqual(self.hook(event="not json").stdout, "")


if __name__ == "__main__":
    unittest.main()
