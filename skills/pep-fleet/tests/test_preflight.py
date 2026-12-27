"""fleet_preflight: the broker runs the pre-flight of a claim's branch or its tooling/<n>, and the tool waits for the
run's end."""

import os
import threading
import time
from pathlib import Path
from unittest import mock

from tests.support import CUBE, FleetCase, pass_line, pepfleet, server, tools
from tests.test_mcp import Answers


class Clock:
    """The time module in tools: a sleep notes its seconds and moves the clock on by them at once."""

    time = staticmethod(time.time)

    def __init__(self):
        self.now, self.slept = 0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


class PreflightTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github({"_ci/preflight.sh": "#!/bin/sh\n"})
        self.box.clone()
        self.box.fake("docker", "mise")
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        record = pepfleet.read_claim(7)
        self.branch, self.worktree = record["branch"], Path(record["worktree"])
        self.ref = f"refs/heads/{self.branch}"
        self.main = self.box.git("rev-parse", "origin/main", cwd=self.box.checkout)
        self.inside(self.worktree)
        patcher = mock.patch.object(tools, "PREFLIGHT_POLL", 0.02)
        patcher.start()
        self.addCleanup(patcher.stop)

    def inside(self, directory):
        """The directory Claude Code started the MCP server in."""
        here = os.getcwd()
        os.chdir(directory)
        self.addCleanup(os.chdir, here)

    def commit(self, text):
        (self.worktree / "work.txt").write_text(text)
        self.box.git("add", "work.txt", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", text, cwd=self.worktree)
        return self.box.git("rev-parse", "HEAD", cwd=self.worktree)

    def preflight(self, **arguments):
        return self.fleet.call("fleet_preflight", arguments)

    def reads(self, sha):
        return self.broker.seen("GET", f"/v1/donor/claims/7/preflight/{sha}")

    def starts(self):
        return self.broker.seen("POST", "/v1/donor/claims/7/preflight")

    def refuse_reads(self, sha, *answers):
        """The statuses, each with its Retry-After, that the next reads of the run answer with."""
        self.broker.fail[("GET", f"/v1/donor/claims/7/preflight/{sha}")] = list(answers)

    def timed(self, **arguments):
        """The answer of a call that polls every 25 s, and the seconds of each of its sleeps."""
        clock = Clock()
        with mock.patch.object(tools, "time", clock), mock.patch.object(tools, "PREFLIGHT_POLL", 25):
            text, failed = self.preflight(**arguments)
        return text, failed, clock.slept

    def sent(self, sha):
        return f"sent {self.branch} at {sha}: the run checks that commit, not the working tree"

    def test_a_run_that_passes_answers_its_commit_base_and_pass_record(self):
        sha = self.commit("first")
        (self.worktree / "README.md").write_text("changed, not committed\n")
        self.broker.run_states = ["running", "passed"]
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        record = self.broker.runs[sha]
        self.assertEqual(text.splitlines(), [
            self.sent(sha),
            f"#7: the pre-flight of {sha} on main passed at {record['finished_at']}",
            f"pass record: {pass_line(sha, 'main')}"])
        self.assertNotIn(CUBE, text)
        [start] = self.starts()
        self.assertEqual((start["query"], start["marker"], start["content_type"]),
                         ({"base": "main", "sha": sha}, ["1"], "application/octet-stream"))
        self.assertEqual(self.broker.preflights[0]["heads"], [[sha, self.ref]])
        self.assertEqual(self.broker.preflights[0]["prerequisites"], [self.main])
        self.assertEqual(len(self.reads(sha)), 2)

    def test_a_commit_that_passed_on_the_base_answers_the_pass_at_once(self):
        sha = self.commit("first")
        self.preflight(timeout=30)
        reads = len(self.reads(sha))
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[2], f"pass record: {pass_line(sha, 'main')}")
        self.assertEqual((len(self.starts()), len(self.reads(sha))), (2, reads))

    def test_the_run_is_on_the_claims_base_branch(self):
        pepfleet.write_claim({**pepfleet.read_claim(7), "base_branch": "feature/planblatt"})
        sha = self.commit("first")
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(self.starts()[0]["query"], {"base": "feature/planblatt", "sha": sha})
        self.assertEqual(text.splitlines()[2], f"pass record: {pass_line(sha, 'feature/planblatt')}")

    def test_the_bundle_leaves_out_what_github_has_of_the_branch(self):
        first = self.commit("first")
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(self.worktree), f"{self.ref}:{self.ref}")
        second = self.commit("second")
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.preflights[0]["heads"], [[second, self.ref]])
        self.assertEqual(self.broker.preflights[0]["prerequisites"], [first])

    def test_a_commit_made_while_the_branch_is_bundled_is_the_one_sent_and_waited_for(self):
        self.commit("first")
        listed, later = pepfleet.github_heads, []

        def heads(*args):
            remote = listed(*args)
            later.append(self.commit("second"))  # another session commits while ls-remote runs
            return remote

        with mock.patch.object(pepfleet, "github_heads", heads):
            text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        [second] = later
        self.assertEqual(self.broker.preflights[0]["heads"], [[second, self.ref]])
        self.assertEqual(self.starts()[0]["query"]["sha"], second)
        self.assertEqual(text.splitlines()[:2], [
            self.sent(second),
            f"#7: the pre-flight of {second} on main passed at {self.broker.runs[second]['finished_at']}"])

    def test_a_run_that_fails_answers_the_last_lines_of_its_log_and_where_the_broker_keeps_it(self):
        sha = self.commit("first")
        self.broker.run_states = ["running", "failed"]
        self.broker.run_tail = "\n".join(f"log line {i}" for i in range(1, 61))
        text, failed = self.preflight(timeout=30)
        self.assertTrue(failed)
        lines = text.splitlines()
        self.assertEqual(lines[:3], [
            self.sent(sha),
            f"#7: the pre-flight of {sha} on main failed at {self.broker.runs[sha]['finished_at']}",
            f"log: the last 50 lines of the 60 the broker keeps with the run's record, which fleet_preflight with "
            f"sha {sha} reads again:"])
        self.assertEqual(lines[3:], [f"  log line {i}" for i in range(11, 61)])
        self.assertNotIn(CUBE, text)

    def test_a_run_that_ended_in_an_error_answers_its_log_too(self):
        sha = self.commit("first")
        self.broker.run_states = ["error"]
        self.broker.run_tail = "colima start failed\nthe run did not end: the machine stopped answering"
        text, failed = self.preflight(timeout=30)
        self.assertTrue(failed)
        self.assertEqual(text.splitlines()[1:], [
            f"#7: the pre-flight of {sha} on main error at {self.broker.runs[sha]['finished_at']}",
            f"log: the last 2 lines the broker keeps with the run's record, which fleet_preflight with sha {sha} "
            "reads again:",
            "  colima start failed",
            "  the run did not end: the machine stopped answering"])

    def test_a_run_still_running_at_the_timeout_says_how_to_read_it_and_the_read_answers_its_end(self):
        sha = self.commit("first")
        self.broker.run_states = ["running"]
        started = time.monotonic()
        text, failed = self.preflight(timeout=1)
        took = time.monotonic() - started
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines(), [
            self.sent(sha),
            f"#7: the pre-flight of {sha} on main still runs after a wait of 1 s; it started at "
            f"{self.broker.runs[sha]['started_at']}. fleet_preflight with sha {sha} reads it again and waits up to "
            "its timeout; a run may take 90 minutes"])
        self.assertGreater(len(self.reads(sha)), 1)
        self.assertGreaterEqual(took, 1)
        self.assertLess(took, 10)
        self.broker.runs[sha]["states"] = ["running", "passed"]
        text, failed = self.preflight(sha=sha, timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines(), [
            f"#7: the pre-flight of {sha} on main passed at {self.broker.runs[sha]['finished_at']}",
            f"pass record: {pass_line(sha, 'main')}"])
        self.assertEqual(len(self.starts()), 1)

    def test_a_read_the_broker_does_not_answer_is_read_again(self):
        sha = self.commit("first")
        self.broker.run_states = ["running", "passed"]
        self.broker.fail[("GET", f"/v1/donor/claims/7/preflight/{sha}")] = [503] * 4
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[2], f"pass record: {pass_line(sha, 'main')}")
        self.assertEqual(len(self.reads(sha)), 6)

    def test_a_read_refused_with_a_wait_is_read_again_after_it_and_not_before_the_poll(self):
        """A read whose wait ends by the deadline comes at the deadline at the latest, as any other."""
        sha = self.commit("first")
        for wait, timeout, slept in (("120", 300, [25, 120]), ("275", 300, [25, 275]), ("10", 300, [25, 25]),
                                     ("3", 30, [25, 5])):
            with self.subTest(wait=wait, timeout=timeout):
                self.broker.runs.clear()
                self.broker.requests.clear()
                self.refuse_reads(sha, (503, wait))
                text, failed, sleeps = self.timed(timeout=timeout)
                self.assertFalse(failed, text)
                self.assertEqual(text.splitlines()[2], f"pass record: {pass_line(sha, 'main')}")
                self.assertEqual((sleeps, len(self.reads(sha))), (slept, 2))

    def test_a_refused_wait_holds_for_the_next_read_alone(self):
        sha = self.commit("first")
        self.broker.run_states = ["running", "passed"]
        self.refuse_reads(sha, (503, "120"))
        text, failed, slept = self.timed(timeout=300)
        self.assertFalse(failed, text)
        self.assertEqual(slept, [25, 120, 25])

    def test_a_read_refused_with_a_wait_past_the_deadline_ends_the_call_and_names_the_wait(self):
        sha = self.commit("first")
        for wait, timeout in ((600, 300), (6, 30), (10, 25)):
            with self.subTest(wait=wait, timeout=timeout):
                self.broker.runs.clear()
                self.broker.requests.clear()
                self.refuse_reads(sha, (503, str(wait)))
                text, failed, slept = self.timed(timeout=timeout)
                self.assertFalse(failed, text)
                self.assertEqual(text.splitlines(), [
                    self.sent(sha),
                    f"#7: the pre-flight of {sha} on main was running when the broker last showed it; it started at "
                    f"{self.broker.runs[sha]['started_at']}. The broker asks for a wait of {wait} s before the next "
                    f"read, which ends after this call's timeout of {timeout} s. After that wait, fleet_preflight with "
                    f"sha {sha} reads it again and waits up to its timeout; a run may take 90 minutes",
                    "the last read got no answer: the server answered HTTP 503 this time (HTTP 503)"])
                self.assertEqual((slept, len(self.reads(sha))), ([25], 1))

    def test_the_first_read_of_a_commit_refused_with_a_wait_is_read_again_after_it(self):
        sha = self.commit("first")
        self.preflight(timeout=30)
        self.refuse_reads(sha, (503, "120"))
        text, failed, slept = self.timed(sha=sha, timeout=300)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[1], f"pass record: {pass_line(sha, 'main')}")
        self.assertEqual(slept, [120])

    def test_the_first_read_of_a_commit_refused_with_a_wait_past_the_deadline_names_the_wait(self):
        sha = self.commit("first")
        self.preflight(timeout=30)
        self.refuse_reads(sha, (503, "600"))
        text, failed, slept = self.timed(sha=sha, timeout=300)
        self.assertEqual((text, failed), (f"the broker shows no pre-flight of {sha} for #7: the server answered HTTP "
                                          f"503 this time (HTTP 503). Wait 600 s, then fleet_preflight with sha {sha} "
                                          "reads it", True))
        self.assertEqual(slept, [])

    def test_a_read_of_a_commit_the_broker_holds_no_run_of_says_to_start_one(self):
        sha = "ab" * 20
        text, failed = self.preflight(sha=sha)
        self.assertEqual((text, failed), (f"the broker holds no pre-flight of {sha} for #7: start one with "
                                          "fleet_preflight without sha, with HEAD at that commit", True))
        self.assertEqual(self.starts(), [])

    def test_a_record_of_a_run_on_another_base_is_no_answer_for_the_claims_base(self):
        sha = self.commit("first")
        self.broker.run_states = ["running"]
        self.preflight(timeout=1)
        self.broker.runs[sha]["base"] = "release/26.1"
        text, failed = self.preflight(sha=sha, timeout=30)
        self.assertEqual((text, failed), (f"#7: the broker's record of {sha} is a run on release/26.1, not on main, "
                                          "the claim's base: a start on release/26.1 replaced the run on main. Start "
                                          "it again with fleet_preflight", True))

    def test_a_start_while_another_run_of_the_claim_goes_on_names_the_run_to_read(self):
        first = self.commit("first")
        self.broker.run_states = ["running"]
        self.preflight(timeout=1)
        second = self.commit("second")
        text, failed = self.preflight(timeout=1)
        self.assertTrue(failed)
        self.assertTrue(text.startswith(f"the broker started no pre-flight of {second}: #7's claim runs one "
                                        f"pre-flight at a time, and the one of {first} on main"), text)
        self.assertTrue(text.endswith(f"(HTTP 409). fleet_preflight with sha {first} reads the run that goes on"),
                        text)

    def test_a_broker_with_no_machine_free_is_its_refusal_sent_once(self):
        sha = self.commit("first")
        self.broker.refuse[("POST", "/v1/donor/claims/7/preflight")] = (503, "no machine is free; try again later")
        text, failed = self.preflight()
        self.assertEqual((text, failed), (f"the broker started no pre-flight of {sha}: no machine is free; try again "
                                          "later (HTTP 503)", True))
        self.assertEqual(len(self.starts()), 1)

    def test_a_start_refused_with_a_wait_names_it_and_is_sent_once(self):
        sha = self.commit("first")
        self.broker.fail[("POST", "/v1/donor/claims/7/preflight")] = [(503, "120")]
        text, failed = self.preflight()
        self.assertEqual((text, failed), (f"the broker started no pre-flight of {sha}: the server answered HTTP 503 "
                                          "this time (HTTP 503). Wait 120 s, then start it again with "
                                          "fleet_preflight", True))
        self.assertEqual(len(self.starts()), 1)

    def test_a_call_outside_a_claims_worktree_is_refused_and_sends_nothing(self):
        for directory in (self.box.checkout, self.box.root):
            for arguments in ({}, {"sha": "ab" * 20}):
                with self.subTest(directory=directory, arguments=arguments):
                    self.inside(directory)
                    text, failed = self.preflight(**arguments)
                    self.assertEqual((text, failed), (f"{directory} is in no worktree of a claim this machine "
                                                      "holds: run fleet_preflight in a Claude Code session started "
                                                      "in the claim's worktree", True))
        self.assertEqual(self.starts(), [])
        self.assertEqual([entry for entry in self.broker.seen("GET") if "preflight" in entry["path"]], [])

    def test_a_worktree_moved_away_from_its_recorded_path_is_found_by_its_push_url(self):
        self.commit("first")
        moved = self.box.root / "elsewhere"
        self.box.git("worktree", "move", str(self.worktree), str(moved), cwd=self.box.checkout)
        self.inside(moved)
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.starts()), 1)

    def test_a_branch_other_than_the_claims_is_refused_and_sends_nothing(self):
        self.commit("first")
        for switch, on in ((["-b", "7-other"], "on 7-other"), (["--detach"], "on a detached HEAD")):
            with self.subTest(on=on):
                self.box.git("checkout", "-q", *switch, cwd=self.worktree)
                text, failed = self.preflight()
                self.assertEqual((text, failed), (f"{self.worktree} is {on}, not on {self.branch}, the branch of the "
                                                  "claim on #7, or on tooling/7: the broker runs the pre-flight of the "
                                                  "claim's branch or of tooling/7 only", True))
        self.assertEqual(self.starts(), [])

    def test_mp_5976_a_head_on_tooling_n_sends_that_branchs_tip(self):
        """MP-5976 A: with HEAD on tooling/7, cut from main, fleet_preflight sends that branch's tip."""
        self.box.git("switch", "-q", "-c", "tooling/7", cwd=self.worktree)
        sha = self.commit("a script")
        text, failed = self.preflight(timeout=30)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines(), [
            f"sent tooling/7 at {sha}: the run checks that commit, not the working tree",
            f"#7: the pre-flight of {sha} on main passed at {self.broker.runs[sha]['finished_at']}",
            f"pass record: {pass_line(sha, 'main')}"])
        self.assertEqual(self.broker.preflights, [{"heads": [[sha, "refs/heads/tooling/7"]],
                                                   "prerequisites": [self.main]}])

    def test_mp_5976_a_head_on_another_issues_tooling_branch_is_refused_and_sends_nothing(self):
        """MP-5976 A: with HEAD on tooling/8 or tooling/7-x in the worktree of the claim on 7, fleet_preflight refuses
        and sends nothing."""
        self.commit("first")
        for branch in ("tooling/8", "tooling/7-x"):
            with self.subTest(branch=branch):
                self.box.git("switch", "-q", "-c", branch, cwd=self.worktree)
                text, failed = self.preflight()
                self.assertEqual((text, failed), (f"{self.worktree} is on {branch}, not on {self.branch}, the branch "
                                                  "of the claim on #7, or on tooling/7: the broker runs the "
                                                  "pre-flight of the claim's branch or of tooling/7 only", True))
        self.assertEqual(self.starts(), [])

    def test_an_orphan_tooling_n_without_the_preflight_script_needs_no_pass_and_sends_nothing(self):
        self.box.git("switch", "-q", "--orphan", "tooling/7", cwd=self.worktree)
        (self.worktree / "flush.sql").write_text("select 1 from dual;\n")
        self.box.git("add", "flush.sql", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", "the rerun's scripts", cwd=self.worktree)
        sha = self.box.git("rev-parse", "HEAD", cwd=self.worktree)
        text, failed = self.preflight()
        self.assertEqual((text, failed), (f"tooling/7 at {sha} has no _ci/preflight.sh, as an orphan tooling/7 has "
                                          "none: its push needs no pass, so no pre-flight runs and nothing was sent",
                                          False))
        self.assertEqual((self.starts(), self.broker.preflights), ([], []))

    def test_a_claims_branch_without_the_preflight_script_needs_no_pass_and_sends_nothing(self):
        """As the checkout's own pre-flight command does, the check holds for any tip, not only tooling/<n>'s."""
        self.box.git("rm", "-q", "_ci/preflight.sh", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", "no pre-flight", cwd=self.worktree)
        sha = self.box.git("rev-parse", "HEAD", cwd=self.worktree)
        text, failed = self.preflight()
        self.assertEqual((text, failed), (f"{self.branch} at {sha} has no _ci/preflight.sh, as an orphan tooling/7 "
                                          "has none: its push needs no pass, so no pre-flight runs and nothing was "
                                          "sent", False))
        self.assertEqual(self.starts(), [])

    def test_a_commit_without_the_preflight_script_made_while_the_branch_is_bundled_needs_no_pass_and_sends_nothing(
            self):
        """The check holds for the commit the bundle carries, not only for the tip read before it."""
        self.commit("first")
        listed, later = pepfleet.github_heads, []

        def heads(*args):
            remote = listed(*args)
            # another session commits the script's removal while ls-remote runs
            self.box.git("rm", "-q", "_ci/preflight.sh", cwd=self.worktree)
            self.box.git("commit", "-q", "-m", "no pre-flight", cwd=self.worktree)
            later.append(self.box.git("rev-parse", "HEAD", cwd=self.worktree))
            return remote

        with mock.patch.object(pepfleet, "github_heads", heads):
            text, failed = self.preflight(timeout=30)
        [second] = later
        self.assertEqual((text, failed), (f"{self.branch} at {second} has no _ci/preflight.sh, as an orphan tooling/7 "
                                          "has none: its push needs no pass, so no pre-flight runs and nothing was "
                                          "sent", False))
        self.assertEqual((self.starts(), self.broker.preflights), ([], []))

    def test_the_arguments_are_checked(self):
        sha = "sha is a full commit id, 40 or 64 lower-case hex digits, as fleet_preflight's answer names it"
        timeout = "timeout is a whole number of seconds, 1 or more"
        for arguments, error in (({"sha": "abc1234"}, sha), ({"sha": "AB" * 20}, sha), ({"sha": 7}, sha),
                                 ({"timeout": 0}, timeout), ({"timeout": "5"}, timeout)):
            self.assertEqual(self.preflight(**arguments), (error, True), arguments)
        self.assertEqual(self.starts(), [])

    def test_a_status_call_is_answered_while_a_preflight_waits(self):
        sha = self.commit("first")
        self.broker.run_states = ["running", "passed"]
        held = threading.Event()
        self.broker.hold[("GET", f"/v1/donor/claims/7/preflight/{sha}")] = held
        self.addCleanup(held.set)
        service = server.Server(self.fleet)
        service.out = Answers()
        service.dispatch({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "fleet_preflight", "arguments": {"timeout": 60}}})
        deadline = time.monotonic() + 30
        while not self.reads(sha) and time.monotonic() < deadline:
            time.sleep(0.02)
        service.dispatch({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                          "params": {"name": "fleet_status", "arguments": {}}})
        status = service.out.messages.get(timeout=30)
        self.assertEqual(status["id"], 2)
        held.set()
        preflight = service.out.messages.get(timeout=30)
        self.assertEqual(preflight["id"], 1)
        self.assertFalse(preflight["result"]["isError"], preflight)
