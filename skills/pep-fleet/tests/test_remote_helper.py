"""git-remote-pepfleet: `git push origin <branch>` in a task worktree sends the broker a bundle of that branch."""

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import BIN, REMOTE_HELPER, REPOSITORY, FleetCase, ServerProcess, load_script, pepfleet, tools

GIT_LFS = pepfleet.which("git-lfs", tools.brew_bins())
# A screenshot's size, with the bytes a multipart body must carry as they are.
SHOT = bytes(range(256)) * 1200 + b"\r\n--pep-fleet-\r\n\r\n"
OID = "ab" * 32
# Whether git-lfs reads each blob as a pointer to OID of size 12. The broker's parsePointer test holds the same
# table: a case changes in both or in neither.
POINTERS = {
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\nsize 12\n": True,
    f"version https://hawser.github.com/spec/v1\noid sha256:{OID}\nsize 12\n": True,
    f"version http://git-media.io/v/2\noid sha256:{OID}\nsize 12\n": True,
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\nsize 12": True,
    f"version https://git-lfs.github.com/spec/v1\r\noid sha256:{OID}\r\nsize 12\r\n": True,
    f"version https://git-lfs.github.com/spec/v1\next-0-foo sha256:{OID}\noid sha256:{OID}\nsize 12\n": True,
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\nsize 012\n": True,
    f"version https://git-lfs.github.com/spec/v1\noid {OID}\nsize 12\n": False,
    f"version https://git-lfs.github.com/spec/v1\nsize 12\noid sha256:{OID}\n": False,
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\nsize 12\nfoo bar\n": False,
    f"version https://git-lfs.github.com/spec/v2\noid sha256:{OID}\nsize 12\n": False,
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\nsize -1\n": False,
    f"version https://git-lfs.github.com/spec/v1\noid sha256:{OID}\n": False,
}


class PointerTest(unittest.TestCase):
    def test_a_blob_is_a_pointer_as_git_lfs_reads_one(self):
        helper = load_script(REMOTE_HELPER)
        for blob, pointer in POINTERS.items():
            with self.subTest(blob=blob):
                self.assertEqual(helper.pointer_oid(blob.encode()), OID if pointer else None)

    @unittest.skipIf(GIT_LFS is None, "git-lfs is not installed")
    def test_git_lfs_reads_the_table_alike(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "blob"
            for blob, pointer in POINTERS.items():
                path.write_bytes(blob.encode())
                with self.subTest(blob=blob):
                    checked = subprocess.run([GIT_LFS, "pointer", "--check", "--file", str(path)], cwd=work,
                                             env=pepfleet.tool_env(), capture_output=True, timeout=30)
                    self.assertEqual(checked.returncode, 0 if pointer else 1, checked.stderr)

# A remote helper that notes what git sends it and accepts every push.
RECORDER = r'''#!{python}
import sys
with open({log!r}, "a") as log:
    for line in iter(sys.stdin.readline, ""):
        log.write(line)
        log.flush()
        line = line.rstrip("\n")
        if line == "capabilities":
            sys.stdout.write("push\noption\n\n")
        elif line.startswith("option "):
            sys.stdout.write("unsupported\n")
        elif line.startswith("list"):
            sys.stdout.write("\n")
        elif line.startswith("push "):
            specs = [line]
            for more in iter(sys.stdin.readline, ""):
                log.write(more)
                if not more.strip():
                    break
                specs.append(more.rstrip("\n"))
            sys.stdout.write("".join(f"ok {{spec.split(':', 1)[1]}}\n" for spec in specs) + "\n")
        elif not line:
            break
        sys.stdout.flush()
'''


class TaskWorktreeCase(FleetCase):
    """The worktree of a claim on ISSUE, and an MCP server whose socket gives the helpers their tokens."""

    ISSUE = 7

    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        self.broker.titles.setdefault(self.ISSUE, "Fleet: keep the rerun's scripts")
        text, failed = self.fleet.call("fleet_take_task", {"issue": self.ISSUE})
        self.assertFalse(failed, text)
        record = pepfleet.read_claim(self.ISSUE)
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

    def pointer(self, content: bytes, stored: bool = True) -> tuple:
        """(oid, pointer text) of an LFS object, stored in the checkout's LFS store unless stored is False."""
        oid = hashlib.sha256(content).hexdigest()
        if stored:
            path = self.box.checkout / ".git" / "lfs" / "objects" / oid[0:2] / oid[2:4] / oid
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return oid, f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {len(content)}\n"

    def commit_files(self, files: dict, message: str) -> str:
        for name, text in files.items():
            (self.worktree / name).write_text(text)
        self.box.git("add", *files, cwd=self.worktree)
        self.box.git("commit", "-q", "-m", message, cwd=self.worktree)
        return self.box.git("rev-parse", "HEAD", cwd=self.worktree)

    def github(self, ref):
        result = subprocess.run(["git", "-C", str(self.box.github), "rev-parse", "--verify", "-q", ref],
                                env=os.environ, capture_output=True, text=True)
        return result.stdout.strip() or None


class RemoteHelperTest(TaskWorktreeCase):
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
        self.assertEqual((push["content_type"], push["lfs"]), ("application/octet-stream", None))
        self.assertEqual(self.github(self.ref), sha)
        self.assertEqual(self.box.git("rev-parse", f"refs/remotes/origin/{self.branch}", cwd=self.worktree), sha)
        self.assertIn(f"the broker pushed {self.branch} at {sha[:9]} (pushed)\n", result.stderr)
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
        only = ("the broker pushes the claim's branch refs/heads/7-<slug>, the slug lower-case words joined by dashes, "
                "or refs/heads/tooling/7 only")
        refusals = {"8-other": only,
                    "7-Upper": only,
                    f"{self.branch}:main": f"push the branch as itself, refs/heads/7-<slug> or refs/heads/tooling/7, "
                                           f"not {self.ref} to refs/heads/main",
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

    def test_git_names_the_source_head_for_the_push_task_py_makes(self):
        """What a remote helper reads for `git push -q -u origin HEAD:refs/heads/<branch>` and `git push origin
        HEAD`: a recording helper on a second remote answers ok and notes its input."""
        log = self.box.root / "helper.log"
        recorder = self.box.fakes / "git-remote-record"
        recorder.write_text(RECORDER.format(python=sys.executable, log=str(log)))
        recorder.chmod(0o755)
        self.box.git("remote", "add", "probe", "record::7", cwd=self.worktree)
        for spec in (f"HEAD:refs/heads/{self.branch}", "HEAD"):
            log.write_text("")
            result = self.push("-q", "-u", "probe", spec)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([line for line in log.read_text().splitlines() if line.startswith("push ")],
                             [f"push HEAD:{self.ref}"], spec)

    def test_head_to_the_branch_goes_as_the_branch(self):
        sha = self.commit("first")
        result = self.push("-q", "-u", "origin", f"HEAD:refs/heads/{self.branch}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[0]["heads"], [[sha, self.ref]])
        self.assertEqual(self.github(self.ref), sha)
        self.assertEqual(self.box.git("config", f"branch.{self.branch}.remote", cwd=self.worktree), "origin")
        second = self.commit("second")
        self.assertEqual(self.push("origin", "HEAD").returncode, 0)
        self.assertEqual(self.github(self.ref), second)

    def test_head_away_from_the_branch_is_refused(self):
        self.commit("first")
        self.box.git("checkout", "-q", "--detach", "HEAD~1", cwd=self.worktree)
        result = self.push("origin", f"HEAD:refs/heads/{self.branch}")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(f"push the branch as itself: HEAD is at {self.main[:9]}, {self.ref} at ", result.stderr)
        self.assertEqual(self.broker.seen("POST", "/v1/donor/push"), [])

    def big_commit(self):
        """A commit of 4 MiB that does not compress, over the fake broker's limit of 1 MiB."""
        (self.worktree / "big.bin").write_bytes(os.urandom(4 << 20))
        self.box.git("add", "big.bin", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", "big", cwd=self.worktree)

    def test_a_bundle_over_the_brokers_limit_is_the_brokers_refusal_not_a_broken_pipe(self):
        self.broker.max_bundle = 1 << 20
        self.big_commit()
        result = self.push("origin", self.branch)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("the bundle is larger than 1 MiB (HTTP 413)", result.stderr)
        self.assertNotIn("Broken pipe", result.stderr)
        self.assertIsNone(self.github(self.ref))

    def test_a_push_the_broker_drops_says_so_with_its_size(self):
        self.broker.drop_push = True
        self.big_commit()
        result = self.push("origin", self.branch)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, r"closed the connection without an answer to a request of 4\.\d MiB")
        self.assertNotIn("Broken pipe", result.stderr)
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/push")), 1)

    def test_a_dry_run_sends_nothing(self):
        self.commit("first")
        result = self.push("--dry-run", "origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.seen("POST", "/v1/donor/push"), [])

    def test_a_new_lfs_pointer_sends_its_object_with_the_bundle(self):
        oid, text = self.pointer(SHOT)
        sha = self.commit_files({".gitattributes": "*.png filter=lfs diff=lfs merge=lfs -text\n", "shot.png": text},
                                "a screenshot")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        push = self.broker.pushes[0]
        self.assertEqual(push["content_type"], "multipart/form-data")
        self.assertEqual(push["lfs"], {oid: SHOT})
        self.assertEqual((push["heads"], push["prerequisites"]), ([[sha, self.ref]], [self.main]))
        self.assertEqual(self.github(self.ref), sha)
        self.assertIn(f"the broker pushed {self.branch} at {sha[:9]} (pushed), 1 LFS object uploaded",
                      result.stderr)

    def test_a_pointer_with_crlf_line_ends_or_an_older_version_line_sends_its_object(self):
        crlf, crlf_text = self.pointer(SHOT)
        hawser, hawser_text = self.pointer(SHOT[::-1])
        self.commit_files({"crlf.png": crlf_text.replace("\n", "\r\n"),
                           "hawser.png": hawser_text.replace("git-lfs.github.com", "hawser.github.com")},
                          "two screenshots")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[0]["lfs"], {crlf: SHOT, hawser: SHOT[::-1]})

    def test_an_lfs_object_missing_locally_is_left_out(self):
        kept, kept_text = self.pointer(SHOT)
        _, missing_text = self.pointer(SHOT[::-1], stored=False)
        self.commit_files({"kept.png": kept_text, "missing.png": missing_text}, "two screenshots")
        self.assertEqual(self.push("origin", self.branch).returncode, 0)
        self.assertEqual(self.broker.pushes[0]["lfs"], {kept: SHOT})
        self.commit_files({"only-missing.png": self.pointer(b"elsewhere", stored=False)[1]}, "one more")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.broker.pushes[1]["content_type"], self.broker.pushes[1]["lfs"]),
                         ("application/octet-stream", None))

    def test_a_pointer_github_has_already_sends_no_object(self):
        seed = self.box.root / "seed"
        _, text = self.pointer(SHOT)
        (seed / "old.png").write_text(text)
        self.box.git("add", "old.png", cwd=seed)
        self.box.git("commit", "-q", "-m", "an older screenshot", cwd=seed)
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(seed), "refs/heads/main:refs/heads/main")
        self.box.git("fetch", "-q", "origin", cwd=self.worktree)
        self.box.git("reset", "-q", "--hard", "origin/main", cwd=self.worktree)
        self.commit("first")
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.broker.pushes[0]["content_type"], self.broker.pushes[0]["lfs"]),
                         ("application/octet-stream", None))

    def test_a_branch_at_mains_tip_sends_none_of_the_objects_its_pointers_name(self):
        seed = self.box.root / "seed"
        oid, text = self.pointer(SHOT)
        (seed / "shot.png").write_text(text)
        self.box.git("add", "shot.png", cwd=seed)
        self.box.git("commit", "-q", "-m", "a screenshot on main", cwd=seed)
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(seed), "refs/heads/main:refs/heads/main")
        self.box.git("fetch", "-q", "origin", cwd=self.worktree)
        self.box.git("reset", "-q", "--hard", "origin/main", cwd=self.worktree)
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stderr)
        push = self.broker.pushes[0]
        self.assertEqual((push["content_type"], push["lfs"]), ("application/octet-stream", None))
        self.assertEqual(push["prerequisites"], [self.main])

    def real_lfs(self):
        os.symlink(os.path.realpath(GIT_LFS), self.box.root / "real" / "git-lfs")
        os.symlink("/bin/sh", self.box.root / "real" / "sh")  # git-lfs starts a custom transfer agent through sh
        self.box.git("lfs", "install", "--local", cwd=self.box.checkout)

    @unittest.skipIf(GIT_LFS is None, "git-lfs is not installed")
    def test_a_real_push_runs_the_agent_and_uploads_nothing_with_the_read_token(self):
        read = f"{self.broker.url}/lfs-read/info/lfs"
        self.box.git("config", "lfs.url", read, cwd=self.box.checkout)
        self.real_lfs()
        (self.worktree / ".gitattributes").write_text("*.png filter=lfs diff=lfs merge=lfs -text\n")
        (self.worktree / "shot.png").write_bytes(SHOT)
        # A pointer whose object only GitHub has: git-lfs lets it through, and the broker checks it.
        (self.worktree / "elsewhere.png").write_text(self.pointer(b"on GitHub", stored=False)[1])
        self.box.git("add", ".gitattributes", "shot.png", "elsewhere.png", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", "a screenshot", cwd=self.worktree)
        oid = hashlib.sha256(SHOT).hexdigest()
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.broker.pushes[0]["lfs"], {oid: SHOT})
        self.assertEqual([entry["path"] for entry in self.broker.requests if entry["path"].startswith("/lfs-read")],
                         [])
        # Downloads keep the checkout's lfs.url, the read token's.
        self.assertIn(f"Endpoint={read} ", self.box.git("lfs", "env", cwd=self.worktree))

    @unittest.skipIf(GIT_LFS is None, "git-lfs is not installed")
    def test_a_real_push_from_a_clone_over_ssh_sends_its_objects_to_the_broker_and_none_over_ssh(self):
        # The developer's own clone, which fleet_setup gives no lfs.url; its ssh here logs and fails.
        log, ssh = self.box.root / "ssh.log", self.box.root / "ssh"
        ssh.write_text(f'#!/bin/sh\necho "$@" >> "{log}"\nexit 1\n')
        ssh.chmod(0o755)
        self.box.git("remote", "set-url", "origin", f"git@github.com:{REPOSITORY}.git", cwd=self.box.checkout)
        self.box.git("config", "core.sshCommand", str(ssh), cwd=self.box.checkout)
        self.real_lfs()
        (self.worktree / ".gitattributes").write_text("*.png filter=lfs diff=lfs merge=lfs -text\n")
        (self.worktree / "shot.png").write_bytes(SHOT)
        self.box.git("add", ".gitattributes", "shot.png", cwd=self.worktree)
        self.box.git("commit", "-q", "-m", "a screenshot", cwd=self.worktree)
        result = self.push("origin", self.branch)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.broker.pushes[0]["lfs"], {hashlib.sha256(SHOT).hexdigest(): SHOT})
        self.assertNotIn("git-lfs", log.read_text() if log.exists() else "")
        # Downloads keep the endpoint git-lfs derives from the SSH origin.
        self.assertIn(f"Endpoint=https://github.com/{REPOSITORY}.git/info/lfs ",
                      self.box.git("lfs", "env", cwd=self.worktree))

    def test_the_main_checkout_still_pushes_to_its_url(self):
        url = self.box.git("remote", "get-url", "--push", "origin", cwd=self.box.checkout)
        self.assertEqual(url, f"{os.environ['PEP_FLEET_GIT_BASE']}/acme/vinculum.git")
        self.assertEqual(self.box.git("remote", "get-url", "--push", "origin", cwd=self.worktree), "pepfleet::7")


class ToolingBranchTest(TaskWorktreeCase):
    """tooling/<n>, the issue's branch for the scripts a later attempt needs, pushed from the claim's worktree."""

    ISSUE = 20156
    TOOLING = "refs/heads/tooling/20156"

    def orphan(self, files: dict) -> str:
        """tooling/20156 made in the claim's worktree as an orphan branch, with one commit of the files; its sha."""
        self.box.git("switch", "-q", "--orphan", "tooling/20156", cwd=self.worktree)
        return self.commit_files(files, "the rerun's scripts")

    def test_mp_5976_a_tooling_n_goes_as_a_bundle_of_that_one_ref(self):
        """MP-5976 A: in the worktree of a claim on 20156, `git push origin tooling/20156` sends one bundle whose one
        ref is refs/heads/tooling/20156, and GitHub gets the branch."""
        sha = self.orphan({"flush.sql": "select 1 from dual;\n"})
        result = self.push("origin", "tooling/20156")
        self.assertEqual(result.returncode, 0, result.stderr)
        [push] = self.broker.pushes
        self.assertEqual((push["issue"], push["lease"]), (20156, None))
        self.assertEqual(push["heads"], [[sha, self.TOOLING]])
        self.assertEqual(push["prerequisites"], [])  # an orphan shares no commit with main
        self.assertEqual(self.github(self.TOOLING), sha)
        self.assertIn(f"the broker pushed tooling/20156 at {sha[:9]} (pushed)\n", result.stderr)

    def test_mp_5976_a_another_issues_or_a_longer_tooling_ref_is_refused_and_sends_nothing(self):
        """MP-5976 A: a push of tooling/20157, tooling/20156-x or tooling/20156/x from the claim's worktree of 20156
        is refused and sends nothing."""
        only = ("the broker pushes the claim's branch refs/heads/20156-<slug>, the slug lower-case words joined by "
                "dashes, or refs/heads/tooling/20156 only")
        for branch in ("tooling/20157", "tooling/20156-x", "tooling/20156/x"):
            with self.subTest(branch=branch):
                self.box.git("branch", branch, cwd=self.worktree)
                result = self.push("origin", branch)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(only, result.stderr)
                self.assertIsNone(self.github(f"refs/heads/{branch}"))
        self.assertEqual(self.broker.seen("POST", "/v1/donor/push"), [])

    def test_mp_5976_a_a_tooling_n_cut_from_main_goes_without_mains_commits(self):
        """MP-5976 A: a tooling/20156 cut from main goes as its own commits, main's tip the prerequisite."""
        self.box.git("switch", "-q", "-c", "tooling/20156", cwd=self.worktree)
        sha = self.commit("a script")
        self.assertEqual(self.push("origin", "tooling/20156").returncode, 0)
        self.assertEqual((self.broker.pushes[0]["heads"], self.broker.pushes[0]["prerequisites"]),
                         ([[sha, self.TOOLING]], [self.main]))

    def test_mp_5976_a_head_on_tooling_n_goes_as_tooling_n(self):
        """MP-5976 A: `git push origin HEAD` on tooling/20156 pushes that branch, as on the claim's branch."""
        sha = self.orphan({"flush.sql": "select 1 from dual;\n"})
        result = self.push("origin", "HEAD")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[0]["heads"], [[sha, self.TOOLING]])
        self.assertEqual(self.github(self.TOOLING), sha)

    def test_mp_5976_a_a_later_push_of_tooling_n_leaves_out_what_github_has_of_it(self):
        """MP-5976 A: a second push of tooling/20156 after GitHub holds it sends a bundle without GitHub's commits."""
        first = self.orphan({"flush.sql": "select 1 from dual;\n"})
        self.assertEqual(self.push("origin", "tooling/20156").returncode, 0)
        second = self.commit_files({"rerun.sh": "#!/bin/sh\n"}, "the rerun")
        result = self.push("origin", "tooling/20156")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[1]["heads"], [[second, self.TOOLING]])
        self.assertEqual(self.broker.pushes[1]["prerequisites"], [first])
        self.assertEqual(self.github(self.TOOLING), second)

    def test_mp_5976_a_force_with_lease_on_tooling_n_sends_the_tip_it_read(self):
        """MP-5976 A: --force-with-lease on tooling/20156 sends GitHub's tip of it as the lease."""
        first = self.orphan({"flush.sql": "select 1 from dual;\n"})
        self.assertEqual(self.push("origin", "tooling/20156").returncode, 0)
        self.box.git("commit", "-q", "--amend", "-m", "the rerun's scripts, amended", cwd=self.worktree)
        amended = self.box.git("rev-parse", "HEAD", cwd=self.worktree)
        result = self.push("--force-with-lease", "origin", "tooling/20156")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[1]["lease"], first)
        self.assertEqual(self.github(self.TOOLING), amended)

    def test_mp_5976_a_a_commit_another_route_added_to_tooling_n_needs_a_lease(self):
        """MP-5976 A: over a commit another route added to GitHub's tooling/20156, a push without a lease is refused,
        by the broker while the commit is not local and by git once it is fetched, and --force-with-lease sends that
        commit as the lease."""
        self.orphan({"flush.sql": "select 1 from dual;\n"})
        self.assertEqual(self.push("origin", "tooling/20156").returncode, 0)
        seed = self.box.root / "seed"
        self.box.git("fetch", "-q", str(self.box.github), f"{self.TOOLING}:{self.TOOLING}", cwd=seed)
        self.box.git("switch", "-q", "tooling/20156", cwd=seed)
        (seed / "picture.txt").write_text("added by another route\n")
        self.box.git("add", "picture.txt", cwd=seed)
        self.box.git("commit", "-q", "-m", "a picture", cwd=seed)
        other = self.box.git("rev-parse", "HEAD", cwd=seed)
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(seed), f"{self.TOOLING}:{self.TOOLING}")
        mine = self.commit_files({"rerun.sh": "#!/bin/sh\n"}, "the rerun")
        # git hands a remote helper a push whose old tip it lacks, so the broker refuses this one.
        result = self.push("origin", "tooling/20156")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non-fast-forward: a force needs a lease (HTTP 409)", result.stderr)
        self.assertEqual(self.github(self.TOOLING), other)
        self.box.git("fetch", "-q", "origin", cwd=self.worktree)
        result = self.push("origin", "tooling/20156")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("[rejected]", result.stderr)
        self.assertEqual(len(self.broker.pushes), 2)
        result = self.push("--force-with-lease", "origin", "tooling/20156")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.broker.pushes[2]["lease"], other)
        self.assertEqual(self.github(self.TOOLING), mine)

    def test_mp_5976_a_a_tooling_n_push_carries_the_lfs_objects_its_commits_add(self):
        """MP-5976 A: the LFS objects the pushed commits of tooling/20156 add go along, as on the claim's branch."""
        oid, text = self.pointer(SHOT)
        sha = self.orphan({".gitattributes": "*.png filter=lfs diff=lfs merge=lfs -text\n", "shot.png": text})
        result = self.push("origin", "tooling/20156")
        self.assertEqual(result.returncode, 0, result.stderr)
        push = self.broker.pushes[0]
        self.assertEqual((push["content_type"], push["lfs"]), ("multipart/form-data", {oid: SHOT}))
        self.assertEqual(push["heads"], [[sha, self.TOOLING]])
        self.assertEqual(self.github(self.TOOLING), sha)
        self.assertIn(f"the broker pushed tooling/20156 at {sha[:9]} (pushed), 1 LFS object uploaded", result.stderr)


if __name__ == "__main__":
    unittest.main()
