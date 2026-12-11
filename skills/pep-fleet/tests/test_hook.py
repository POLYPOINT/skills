"""hooks/claim-renew.py: a tool call in a claim's worktree renews the claim through the broker when it is due."""

import fcntl
import importlib.util
import json
import subprocess
import sys
import threading
import time
import unittest

from tests.support import HOOK, FleetCase, pepfleet, usage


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
        data = event if isinstance(event, str) else json.dumps(event)
        result = subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, text=True,
                                timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def renews(self):
        return self.broker.seen("PUT", "/v1/donor/claims/7")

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
        spec = importlib.util.spec_from_file_location("claim_renew", HOOK)
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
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
