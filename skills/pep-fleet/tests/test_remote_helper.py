"""git-remote-pepfleet: `git push origin <branch>` in a task worktree sends the broker a bundle of that branch."""

import os
import subprocess
import unittest
from pathlib import Path

from tests.support import BIN, FleetCase, ServerProcess, pepfleet


class RemoteHelperTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        record = pepfleet.read_claim(7)
        self.branch, self.worktree = record["branch"], Path(record["worktree"])
        self.ref = f"refs/heads/{self.branch}"
        self.main = self.box.git("rev-parse", "origin/main", cwd=self.box.checkout)
        self.server = ServerProcess(dict(os.environ))
        self.addCleanup(self.server.stop)

    def commit(self, text, amend=False):
        (self.worktree / "work.txt").write_text(text)
        self.box.git("add", "work.txt", cwd=self.worktree)
        self.box.git("commit", "-q", *(["--amend"] if amend else []), "-m", text, cwd=self.worktree)
        return self.box.git("rev-parse", "HEAD", cwd=self.worktree)

    def push(self, *args):
        env = dict(os.environ, PATH=os.pathsep.join([str(BIN), os.environ["PATH"]]))
        return subprocess.run(["git", "push", *args], cwd=self.worktree, env=env, capture_output=True, text=True,
                              timeout=120)

    def github(self, ref):
        result = subprocess.run(["git", "-C", str(self.box.github), "rev-parse", "--verify", "-q", ref],
                                env=os.environ, capture_output=True, text=True)
        return result.stdout.strip() or None

    def test_a_new_branch_goes_as_a_bundle_of_that_ref_without_main(self):
        sha = self.commit("first")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.broker.pushes), 1)
        push = self.broker.pushes[0]
        self.assertEqual(push["issue"], 7)
        self.assertIsNone(push["lease"])
        self.assertEqual(push["heads"], [[sha, self.ref]])
        self.assertEqual(push["prerequisites"], [self.main])
        self.assertEqual(self.github(self.ref), sha)
        self.assertEqual(self.box.git("rev-parse", f"refs/remotes/origin/{self.branch}", cwd=self.worktree), sha)
        self.assertIn(f"the broker pushed {self.branch} at {sha[:9]} (pushed)", result.stderr)
        tokens = self.broker.seen("POST", "/v1/donor/token")
        self.assertEqual([entry["query"] for entry in tokens], [{"kind": "github", "issue": "7"}, {"kind": "github"}])

    def test_a_later_push_leaves_out_what_github_has_of_the_branch(self):
        first = self.commit("first")
        self.assertEqual(self.push("origin", self.branch).returncode, 0)
        second = self.commit("second")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[1]["prerequisites"], [first])
        self.assertEqual(self.github(self.ref), second)

    def advance_main(self):
        """A second commit on GitHub's main, and the worktree's branch moved to it untouched; (old, new) main."""
        seed = self.box.root / "seed"
        (seed / "later.txt").write_text("later\n")
        self.box.git("add", "later.txt", cwd=seed)
        self.box.git("commit", "-q", "-m", "later", cwd=seed)
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(seed), "refs/heads/main:refs/heads/main")
        self.box.git("fetch", "-q", "origin", cwd=self.worktree)
        self.box.git("reset", "-q", "--hard", "origin/main", cwd=self.worktree)
        return self.main, self.box.git("rev-parse", "origin/main", cwd=self.worktree)

    def test_an_untouched_branch_at_mains_tip_goes_as_that_commit_alone(self):
        old, tip = self.advance_main()
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        push = self.broker.pushes[0]
        self.assertEqual(push["heads"], [[tip, self.ref]])
        self.assertEqual(push["prerequisites"], [old])
        self.assertEqual(self.github(self.ref), tip)

    def test_a_global_follow_tags_pushes_the_branch_without_its_tags(self):
        _, tip = self.advance_main()
        self.box.git("tag", "-a", "-m", "baseline", "baseline", tip, cwd=self.worktree)
        self.box.git("config", "--global", "push.followTags", "true", cwd=self.worktree)
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.broker.pushes), 1)
        self.assertEqual(self.github(self.ref), tip)

    def test_force_with_lease_sends_the_lease(self):
        first = self.commit("first")
        self.assertEqual(self.push("origin", self.branch).returncode, 0)
        amended = self.commit("first, amended", amend=True)
        result = self.push("--force-with-lease", "origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[1]["lease"], first)
        self.assertEqual(self.github(self.ref), amended)

    def test_a_force_without_a_lease_is_the_brokers_refusal(self):
        first = self.commit("first")
        self.assertEqual(self.push("origin", self.branch).returncode, 0)
        self.commit("first, amended", amend=True)
        result = self.push("--force", "origin", self.branch)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non-fast-forward: a force needs a lease (HTTP 409)", result.stderr)
        self.assertIsNone(self.broker.pushes[1]["lease"])
        self.assertEqual(self.github(self.ref), first)

    def test_a_stale_lease_stops_in_git_before_the_broker(self):
        self.commit("first")
        self.assertEqual(self.push("origin", self.branch).returncode, 0)
        self.commit("first, amended", amend=True)
        result = self.push(f"--force-with-lease={self.branch}:{self.main}", "origin", self.branch)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("stale info", result.stderr)
        self.assertEqual(len(self.broker.pushes), 1)

    def test_another_ref_is_refused_without_reaching_the_broker(self):
        self.commit("first")
        self.box.git("branch", "8-other", cwd=self.worktree)
        self.box.git("branch", "7-Upper", cwd=self.worktree)
        refusals = {"8-other": "the broker pushes the claim's branch refs/heads/7-<slug> only",
                    "7-Upper": "the broker pushes the claim's branch refs/heads/7-<slug> only",
                    f"{self.branch}:main": f"push the branch as itself, refs/heads/7-<slug>, not {self.ref} to "
                                           "refs/heads/main",
                    f"{self.branch}:refs/heads/7-elsewhere": "push the branch as itself",
                    f":{self.ref}": "the broker deletes no branch"}
        for spec, why in refusals.items():
            result = self.push("origin", spec)
            self.assertNotEqual(result.returncode, 0, spec)
            self.assertIn(why, result.stderr, spec)
        self.assertEqual(self.broker.seen("POST", "/v1/donor/push"), [])
        self.assertIsNone(self.github("refs/heads/8-other"))

    def test_a_branch_at_mains_tip_sends_its_commit(self):
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[0]["heads"], [[self.main, self.ref]])
        self.assertEqual(self.github(self.ref), self.main)

    def test_a_dry_run_sends_nothing(self):
        self.commit("first")
        result = self.push("--dry-run", "origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.seen("POST", "/v1/donor/push"), [])

    def test_the_main_checkout_still_pushes_to_its_url(self):
        url = self.box.git("remote", "get-url", "--push", "origin", cwd=self.box.checkout)
        self.assertEqual(url, f"{os.environ['PEP_FLEET_GIT_BASE']}/acme/vinculum.git")
        self.assertEqual(self.box.git("remote", "get-url", "--push", "origin", cwd=self.worktree), "pepfleet::7")


if __name__ == "__main__":
    unittest.main()
