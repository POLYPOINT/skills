"""fleet_setup with fake brew, tailscale, docker, colima, gh, git-lfs and mise on a PATH of temporary directories."""

import http.server
import os
import shutil
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

from tests.support import LOGIN, PINS, REFERENCE_NOTE, FleetCase, pepfleet, tools


class SetupTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.fake("brew", directory=self.box.homebrew)
        self.box.tailscale()

    def setup_lines(self, **arguments):
        text, failed = self.fleet.call("fleet_setup", arguments)
        return self.lines(text), failed

    def brew_calls(self):
        return [call[1:-2] for call in self.box.calls() if call[0] == "brew"]

    def test_a_ready_machine_installs_nothing(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.clone()
        lines, failed = self.setup_lines()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(lines, [
            f"homebrew: present at {self.box.homebrew / 'brew'}",
            f"tailscale: present, logged in as {LOGIN}",
            "docker: present: docker info answers",
            "gh: present",
            "git-lfs: present",
            f"vinculum: present at {self.box.checkout}, credential helper and LFS set",
            "mise: present",
            f"mise install: done in {self.box.checkout}",
            f"p2: not cloned: {self.box.checkout / REFERENCE_NOTE} names no clone URL for it",
            f"ansible: not cloned: {self.box.checkout / REFERENCE_NOTE} names no clone URL for it",
            "Next: fleet_health.",
        ])
        self.assertEqual(self.brew_calls(), [])
        mise = [call for call in self.box.calls() if call[0] == "mise"]
        self.assertEqual(mise, [["mise", "install", str(self.box.checkout), "1"]])
        self.assertEqual(pepfleet.config(), {"checkout": str(self.box.checkout)})
        again, _ = self.setup_lines()
        self.assertIn(f"vinculum: present at {self.box.checkout}", again)

    def test_the_checkouts_pins_are_installed_and_a_failure_is_mises_error_line(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.clone()
        lines, failed = self.setup_lines()
        self.assertFalse(failed, "\n".join(lines))
        self.assertTrue((self.box.mise_home("node", PINS["node"]) / "bin").is_dir())
        (self.box.root / "mise-fails").touch()
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertIn("mise install: failed: mise install exited 1: Failed to install "
                      "core:java@temurin-25.0.4.1+1.0.LTS: HTTP status client error (404 Not Found)", lines)

    def test_a_checkout_with_lfs_pointers_left_pulls_them(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.clone()
        self.setup_lines()
        pulls = lambda: [call for call in self.box.calls() if call[0] == "git-lfs" and call[1] == "pull"]  # noqa: E731
        self.assertEqual(pulls(), [])
        (self.box.root / "lfs-files").write_text("0123456789 * a.png\n9876543210 - b.png\n")
        lines, failed = self.setup_lines()
        self.assertFalse(failed, "\n".join(lines))
        self.assertIn(f"vinculum: present at {self.box.checkout}, LFS objects pulled", lines)
        self.assertEqual(len(pulls()), 1)

    def test_a_bare_machine_gets_docker_tools_clone_and_mise(self):
        self.box.fake("tailscale", "docker")
        lines, failed = self.setup_lines()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(lines[2:], [
            "docker: installed colima, colima started",
            "gh: installed",
            "git-lfs: installed",
            f"vinculum: cloned into {self.box.checkout}",
            "mise: installed",
            f"mise install: done in {self.box.checkout}",
            f"p2: not cloned: {self.box.checkout / REFERENCE_NOTE} names no clone URL for it",
            f"ansible: not cloned: {self.box.checkout / REFERENCE_NOTE} names no clone URL for it",
            "Next: fleet_health.",
        ])
        self.assertEqual(self.brew_calls(), [["install", "colima"], ["install", "gh"], ["install", "git-lfs"],
                                             ["install", "mise"]])
        self.assertIn(["colima", "start"], [call[:2] for call in self.box.calls()])
        base = os.environ["PEP_FLEET_GIT_BASE"]
        url = f"{base}/acme/vinculum.git"
        config = lambda key: self.box.git("config", "--get-all", key, cwd=self.box.checkout).split("\n")  # noqa: E731
        self.assertEqual(config(f"credential.{base}.helper"), ["", "pepfleet"])
        self.assertEqual(config("lfs.url"), [f"{url}/info/lfs"])
        self.assertEqual(config(f"lfs.{url}/info/lfs.locksverify"), ["false"])
        self.assertEqual(config("remote.origin.url"), [url])
        self.assertTrue((self.box.checkout / "_fleet" / "versions.json").is_file())
        lfs = [call[1:3] for call in self.box.calls() if call[0] == "git-lfs"]
        self.assertEqual(lfs, [["install", "--local"], ["pull", str(self.box.checkout)]])

    def test_without_homebrew_it_prints_the_installer_and_stops(self):
        os.unlink(self.box.homebrew / "brew")
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertEqual(lines[0], "homebrew: missing. Install it in your terminal, where its installer asks your "
                                   "password once:")
        self.assertEqual(lines[1].strip(), tools.HOMEBREW_INSTALL)
        self.assertEqual(lines[2], "then run fleet_setup again.")
        self.assertEqual(self.box.calls(), [])

    def test_without_tailscale_it_installs_the_cask_and_stops_for_the_login(self):
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertEqual(self.brew_calls(), [["install", "--cask", "tailscale-app"]])
        self.assertEqual(lines[-1], "tailscale: installed. Open Tailscale, log in with your company login, then run "
                                    "fleet_setup again.")

    def test_a_cask_that_needs_a_password_says_how_to_install_it(self):
        (self.box.root / "brew-fails").touch()
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertIn("a terminal is required", lines[-1])
        self.assertIn("`brew install --cask tailscale-app`", lines[-1])

    def test_a_tailnet_without_a_login_stops(self):
        self.box.fake("tailscale")
        self.box.tailscale(backend="NeedsLogin", login="")
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertEqual(lines[-1], "tailscale: present but not connected (NeedsLogin). Open Tailscale, log in "
                                    "with your company login, then run fleet_setup again.")
        self.assertEqual(self.brew_calls(), [])

    def test_a_checkout_of_another_repository_is_refused(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.checkout.mkdir()
        self.box.git("init", "-q", cwd=self.box.checkout)
        self.box.git("remote", "add", "origin", "https://example.com/other.git", cwd=self.box.checkout)
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertIn("is a clone of https://example.com/other.git", "\n".join(lines))
        self.assertIn("mise install: skipped: no checkout", lines)
        self.assertIn("p2: not cloned: no vinculum checkout to read its clone URL from", lines)

    def test_a_checkout_cloned_over_ssh_is_taken(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.clone()
        for origin in ("git@github.com:acme/vinculum.git", "ssh://git@github.com/Acme/Vinculum",
                       "git@github.com:acme/vinculum/"):
            self.box.git("remote", "set-url", "origin", origin, cwd=self.box.checkout)
            lines, failed = self.setup_lines()
            self.assertFalse(failed, lines)
            self.assertTrue(any(line.startswith(f"vinculum: present at {self.box.checkout}") for line in lines), lines)
            self.assertEqual(self.box.git("remote", "get-url", "origin", cwd=self.box.checkout), origin)
            # The developer's own GitHub credentials stay: no read token for HTTPS, no LFS settings.
            local = subprocess.run(["git", "config", "--local", "--get-regexp", r"^credential\.|^lfs\."],
                                   cwd=self.box.checkout, env=os.environ, capture_output=True, text=True)
            self.assertEqual(local.stdout, "")

    def test_a_checkout_of_another_repository_over_ssh_is_refused(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        self.box.clone()
        self.box.git("remote", "set-url", "origin", "git@github.com:acme/other.git", cwd=self.box.checkout)
        lines, failed = self.setup_lines()
        self.assertTrue(failed)
        self.assertIn("is a clone of git@github.com:acme/other.git", "\n".join(lines))

    def test_the_checkout_argument_wins(self):
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.docker_up()
        elsewhere = self.box.root / "repos" / "elsewhere"
        lines, failed = self.setup_lines(checkout=str(elsewhere))
        self.assertFalse(failed, "\n".join(lines))
        self.assertIn(f"vinculum: cloned into {elsewhere}", lines)
        self.assertEqual(pepfleet.config()["checkout"], str(elsewhere))

    def test_references_that_are_no_map_of_repo_names_to_paths_are_refused(self):
        for references in (["p2"], {"p2": 2}, "~/src/p2"):
            with self.subTest(references=references):
                text, failed = self.fleet.call("fleet_setup", {"references": references})
                self.assertTrue(failed)
                self.assertEqual(text, 'references maps repo names to checkout paths, as {"p2": "~/src/p2"}')
        self.assertEqual(self.box.calls(), [])

    def test_setup_is_for_macos(self):
        text, failed = tools.Fleet(self.store, platform="linux").call("fleet_setup", {})
        self.assertTrue(failed)
        self.assertTrue(text.startswith("fleet_setup supports macOS only, and this machine runs linux."))
        self.assertEqual(self.box.calls(), [])


class Unauthorized(http.server.BaseHTTPRequestHandler):
    """A git server over HTTP that wants a login for every request, and notes the Authorization header of each."""

    seen = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        Unauthorized.seen.append(self.headers.get("Authorization"))
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="git"')
        self.send_header("Content-Length", "0")
        self.end_headers()


class ReferenceReposTest(FleetCase):
    """fleet_setup's reference repos on a machine that has everything else."""

    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.fake("brew", directory=self.box.homebrew)
        self.box.fake("tailscale", "docker", "gh", "git-lfs", "mise")
        self.box.tailscale()
        self.box.docker_up()
        self.box.clone()
        self.repos = Path(os.environ["HOME"]) / "repos"

    def setup_lines(self, **arguments):
        text, failed = self.fleet.call("fleet_setup", arguments)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[-1], "Next: fleet_health.")
        return {line.split(":", 1)[0]: line for line in self.lines(text)}

    def own(self, name: str, origin: str) -> Path:
        """The developer's own checkout of a reference repo, outside ~/repos, whose origin is the URL given."""
        path = self.box.root / "own" / name
        path.mkdir(parents=True)
        self.box.git("init", "-q", cwd=path)
        self.box.git("remote", "add", "origin", origin, cwd=path)
        return path

    @staticmethod
    def snapshot(path: Path) -> dict:
        """Each directory and file under path with its size and mtime: a lock file made and removed changes its
        directory's mtime."""
        return {str(entry): (entry.lstat().st_size, entry.lstat().st_mtime_ns) for entry in [path, *path.rglob("*")]}

    def test_missing_reference_repos_are_cloned_from_the_checkouts_urls_without_blobs_or_the_plugins_helper(self):
        p2, ansible = self.box.reference_origin("p2"), self.box.reference_origin("ansible")
        self.box.reference_note({"pdx": "file:///nowhere/pdx.git", "p2": f"file://{p2}", "ansible": f"file://{ansible}"})
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: cloned into {self.repos / 'p2'}")
        self.assertEqual(lines["ansible"], f"ansible: cloned into {self.repos / 'ansible'}")
        for name, origin in (("p2", p2), ("ansible", ansible)):
            clone = self.repos / name
            self.assertEqual((clone / "README.md").read_text(), f"{name}\n")
            self.assertEqual(self.box.git("config", "remote.origin.url", cwd=clone), f"file://{origin}")
            self.assertEqual(self.box.git("config", "remote.origin.partialclonefilter", cwd=clone), "blob:none")
            local = subprocess.run(["git", "config", "--local", "--get-regexp", r"^credential\.|^lfs\."], cwd=clone,
                                   env=os.environ, capture_output=True, text=True)
            self.assertEqual(local.stdout, "")
        self.assertEqual(sorted(path.name for path in self.repos.iterdir()), ["ansible", "p2"])
        self.assertFalse((self.repos / "pdx").exists())

    def test_present_reference_repos_are_left_alone(self):
        self.box.reference_checkouts("p2", "ansible")
        self.box.reference_note({"p2": "file:///nowhere/p2.git", "ansible": "file:///nowhere/ansible.git"})
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: present at {self.repos / 'p2'}")
        self.assertEqual(lines["ansible"], f"ansible: present at {self.repos / 'ansible'}")

    def test_a_failed_clone_is_its_line_and_fails_no_setup(self):
        p2 = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{p2}", "ansible": f"file://{self.box.root}/no-such-origin.git"})
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: cloned into {self.repos / 'p2'}")
        self.assertTrue(lines["ansible"].startswith("ansible: not cloned: git clone exited 128: fatal: "),
                        lines["ansible"])
        self.assertIn("no-such-origin.git", lines["ansible"])
        self.assertEqual(sorted(path.name for path in self.repos.iterdir()), ["p2"])

    def test_a_row_the_note_lacks_is_its_line_and_the_other_repo_is_cloned(self):
        ansible = self.box.reference_origin("ansible")
        note = self.box.reference_note({"ansible": f"file://{ansible}"})
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: not cloned: {note} names no clone URL for it")
        self.assertEqual(lines["ansible"], f"ansible: cloned into {self.repos / 'ansible'}")

    def test_a_directory_in_the_way_is_not_cloned_over(self):
        self.box.reference_note({"p2": f"file://{self.box.reference_origin('p2')}", "ansible": "file:///nowhere"})
        (self.repos / "p2").mkdir(parents=True)
        (self.repos / "p2" / "notes.txt").write_text("mine\n")
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: not cloned: {self.repos / 'p2'} exists and is no git checkout")
        self.assertEqual((self.repos / "p2" / "notes.txt").read_text(), "mine\n")

    def test_the_staging_clone_of_a_setup_running_at_the_same_time_is_left_alone(self):
        self.box.reference_note({"p2": f"file://{self.box.reference_origin('p2')}", "ansible": "file:///nowhere"})
        staging = self.repos / ".p2.pep-fleet-clone"  # the other setup's, until 0.5.0's fixed name
        (staging / ".git").mkdir(parents=True)
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: cloned into {self.repos / 'p2'}")
        self.assertTrue((staging / ".git").is_dir())

    def test_a_file_where_the_repos_directory_belongs_is_a_line_for_each_repo_and_fails_no_setup(self):
        self.box.reference_note({"p2": "file:///nowhere/p2.git", "ansible": "file:///nowhere/ansible.git"})
        self.repos.write_text("not a directory\n")
        lines = self.setup_lines()
        for name in ("p2", "ansible"):
            self.assertEqual(lines[name], f"{name}: not cloned: no clone in {self.repos}: File exists")

    def test_given_checkouts_are_recorded_and_nothing_is_cloned_or_changed(self):
        p2_origin, ansible_origin = self.box.reference_origin("p2"), self.box.reference_origin("ansible")
        self.box.reference_note({"p2": f"file://{p2_origin}", "ansible": f"file://{ansible_origin}"})
        p2 = self.own("p2", f"file://{p2_origin}")
        # ansible: a linked worktree of the developer's clone, whose origin is the same repo by its path, given under ~.
        clone = self.own("ansible", f"{ansible_origin}/")
        self.box.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=clone)
        home = Path(os.environ["HOME"])
        self.box.git("worktree", "add", "-q", str(home / "src" / "ansible"), cwd=clone)
        before = {path: self.snapshot(path) for path in (p2, clone, home / "src" / "ansible")}
        lines = self.setup_lines(references={"p2": str(p2), "ansible": "~/src/ansible"})
        self.assertEqual(lines["p2"], f"p2: uses {p2}")
        self.assertEqual(lines["ansible"], f"ansible: uses {home / 'src' / 'ansible'}")
        recorded = {"p2": str(p2), "ansible": str(home / "src" / "ansible")}
        self.assertEqual(pepfleet.config()["references"], recorded)
        # A later setup checks them again and clones nothing while they are recorded.
        again = self.setup_lines()
        self.assertEqual((again["p2"], again["ansible"]), (lines["p2"], lines["ansible"]))
        self.assertEqual(pepfleet.config()["references"], recorded)
        self.assertFalse(self.repos.exists())
        self.assertEqual({path: self.snapshot(path) for path in before}, before)

    def test_paths_given_later_merge_with_the_recorded_ones_for_any_repo_the_note_names(self):
        p2_origin, pdx_origin = self.box.reference_origin("p2"), self.box.reference_origin("pdx")
        ansible_origin = self.box.reference_origin("ansible")
        self.box.reference_note({"p2": f"file://{p2_origin}", "ansible": f"file://{ansible_origin}",
                                 "pdx": f"file://{pdx_origin}"})
        p2, pdx = self.own("p2", f"file://{p2_origin}"), self.own("pdx", f"file://{pdx_origin}")
        first = self.setup_lines(references={"p2": str(p2)})
        self.assertEqual(first["ansible"], f"ansible: cloned into {self.repos / 'ansible'}")
        lines = self.setup_lines(references={"pdx": str(pdx)})
        self.assertEqual([lines["p2"], lines["pdx"]], [f"p2: uses {p2}", f"pdx: uses {pdx}"])
        self.assertEqual(pepfleet.config()["references"], {"p2": str(p2), "pdx": str(pdx)})
        self.assertEqual(sorted(path.name for path in self.repos.iterdir()), ["ansible"])

    def test_a_path_that_is_no_git_checkout_or_a_clone_of_another_repo_is_refused_neither_recorded_nor_cloned(self):
        p2_origin, ansible_origin = self.box.reference_origin("p2"), self.box.reference_origin("ansible")
        self.box.reference_note({"p2": f"file://{p2_origin}", "ansible": f"file://{ansible_origin}"})
        plain = self.box.root / "own" / "p2"
        plain.mkdir(parents=True)
        (plain / "notes.txt").write_text("mine\n")
        other = self.own("ansible", "https://me:s3cret@git.example.com/acme/other.git")
        text, failed = self.fleet.call("fleet_setup", {"references": {"p2": str(plain), "ansible": str(other)}})
        self.assertFalse(failed, text)
        self.assertNotIn("s3cret", text)
        lines = {line.split(":", 1)[0]: line for line in self.lines(text)}
        self.assertTrue(lines["p2"].startswith(f"p2: not recorded: {plain} is no git checkout: fatal: "), lines["p2"])
        self.assertEqual(lines["ansible"], f"ansible: not recorded: {other} is a clone of "
                                           f"https://me@git.example.com/acme/other.git, not file://{ansible_origin}")
        self.assertNotIn("references", pepfleet.config())
        self.assertFalse(self.repos.exists())

    def test_a_relative_path_a_subdirectory_a_bare_repository_and_a_repo_without_a_row_are_refused(self):
        url = f"file://{self.box.reference_origin('p2')}"
        note = self.box.reference_note({"p2": url, "ansible": "file:///nowhere/ansible.git"})
        self.box.reference_checkouts("ansible")
        p2 = self.own("p2", url)
        (p2 / "delphi").mkdir()
        unconnected = self.box.root / "own" / "unconnected"
        unconnected.mkdir()
        self.box.git("init", "-q", cwd=unconnected)
        bare = self.box.root / "reference-origins" / "p2.git"
        for given, why in (("own/p2", "own/p2 is a relative path: give an absolute one, or one that starts with ~"),
                           (str(p2 / "delphi"), f"{p2 / 'delphi'} is inside the checkout {p2}, not its top level: "
                                                f"give {p2}"),
                           (str(self.box.root / "nowhere"), f"{self.box.root / 'nowhere'} is no directory"),
                           (str(unconnected), f"{unconnected} has no remote origin, so it is no clone of {url}")):
            with self.subTest(given=given):
                self.assertEqual(self.setup_lines(references={"p2": given})["p2"], f"p2: not recorded: {why}")
        line = self.setup_lines(references={"p2": str(bare)})["p2"]
        self.assertTrue(line.startswith(f"p2: not recorded: {bare} is no git checkout: fatal: "), line)
        self.assertFalse((self.repos / "p2").exists())
        lines = self.setup_lines(references={"pdx": str(p2)})
        self.assertEqual(lines["pdx"], f"pdx: not recorded: {note} names no clone URL for it")
        self.assertNotIn("references", pepfleet.config())

    def test_an_origin_git_rewrites_is_compared_as_git_fetches_from_it(self):
        origin = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{origin}", "ansible": "file:///nowhere/ansible.git"})
        p2 = self.own("p2", "legacy:p2.git")
        self.box.git("config", f"url.file://{origin.parent}/.insteadOf", "legacy:", cwd=p2)
        self.assertEqual(self.setup_lines(references={"p2": str(p2)})["p2"], f"p2: uses {p2}")

    def test_a_clone_of_the_noted_url_git_rewrites_is_compared_as_git_fetches_from_both(self):
        origin = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{origin}", "ansible": "file:///nowhere/ansible.git"})
        p2 = self.own("p2", f"file://{origin}")
        self.box.git("config", "url.alias:v3/p2.insteadOf", f"file://{origin}", cwd=p2)
        self.assertEqual(self.setup_lines(references={"p2": str(p2)})["p2"], f"p2: uses {p2}")

    def test_a_checkout_another_setup_records_meanwhile_stays_recorded(self):
        p2_origin, ansible_origin = self.box.reference_origin("p2"), self.box.reference_origin("ansible")
        self.box.reference_note({"p2": f"file://{p2_origin}", "ansible": f"file://{ansible_origin}"})
        p2, ansible = self.own("p2", f"file://{p2_origin}"), self.own("ansible", f"file://{ansible_origin}")
        in_repos = tools.Fleet._in_repos

        def meanwhile(name, *arguments):  # a second setup, given ansible, ends while this one clones it
            pepfleet.save_config(references={"ansible": str(ansible)})
            return in_repos(name, *arguments)

        with mock.patch.object(tools.Fleet, "_in_repos", meanwhile):
            self.assertEqual(self.setup_lines(references={"p2": str(p2)})["p2"], f"p2: uses {p2}")
        self.assertEqual(pepfleet.config()["references"], {"p2": str(p2), "ansible": str(ansible)})

    def test_a_recorded_checkout_that_is_gone_is_said_and_not_cloned_until_an_empty_path_forgets_it(self):
        origin = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{origin}", "ansible": "file:///nowhere/ansible.git"})
        self.box.reference_checkouts("ansible")
        p2 = self.own("p2", f"file://{origin}")
        self.setup_lines(references={"p2": str(p2)})
        shutil.rmtree(p2)
        lines = self.setup_lines()
        self.assertEqual(lines["p2"], f"p2: recorded {p2}, but {p2} is no directory: give fleet_setup its path in "
                                      'references again, or "" to forget it')
        self.assertFalse((self.repos / "p2").exists())
        self.assertEqual(pepfleet.config()["references"], {"p2": str(p2)})
        lines = self.setup_lines(references={"p2": ""})
        self.assertEqual(lines["p2"], f"p2: forgot {p2}; cloned into {self.repos / 'p2'}")
        self.assertEqual(pepfleet.config()["references"], {})

    def test_a_refused_path_keeps_the_recorded_one(self):
        origin = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{origin}", "ansible": "file:///nowhere/ansible.git"})
        p2 = self.own("p2", f"file://{origin}")
        self.setup_lines(references={"p2": str(p2)})
        nowhere = self.box.root / "nowhere"
        lines = self.setup_lines(references={"p2": str(nowhere)})
        self.assertEqual(lines["p2"], f"p2: not recorded: {nowhere} is no directory; the recorded {p2} stays")
        self.assertEqual(pepfleet.config()["references"], {"p2": str(p2)})

    def test_without_a_vinculum_checkout_a_path_is_refused_and_a_recorded_one_kept_unchecked(self):
        origin = self.box.reference_origin("p2")
        self.box.reference_note({"p2": f"file://{origin}", "ansible": "file:///nowhere/ansible.git"})
        p2 = self.own("p2", f"file://{origin}")
        self.setup_lines(references={"p2": str(p2)})
        elsewhere = self.box.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "notes.txt").write_text("mine\n")
        ansible = self.own("ansible", "file:///nowhere/ansible.git")
        text, failed = self.fleet.call("fleet_setup", {"checkout": str(elsewhere),
                                                       "references": {"ansible": str(ansible)}})
        self.assertTrue(failed)
        lines = {line.split(":", 1)[0]: line for line in self.lines(text)}
        self.assertEqual(lines["p2"], f"p2: recorded {p2}, not checked: no vinculum checkout to read its clone URL "
                                      "from")
        self.assertEqual(lines["ansible"], "ansible: not recorded: no vinculum checkout to read its clone URL from")
        self.assertEqual(pepfleet.config()["references"], {"p2": str(p2)})

    def test_a_clone_that_needs_a_login_fails_at_once_and_prints_none(self):
        Unauthorized.seen = []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Unauthorized)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"127.0.0.1:{server.server_address[1]}"
        self.box.reference_note({"p2": f"http://{base}/p2.git", "ansible": f"http://dev:s3cret@{base}/ansible.git"})
        text, failed = self.fleet.call("fleet_setup", {})
        self.assertFalse(failed, text)
        self.assertNotIn("s3cret", text)
        lines = {line.split(":", 1)[0]: line for line in self.lines(text)}
        self.assertIn("terminal prompts disabled", lines["p2"])
        self.assertTrue(lines["ansible"].startswith("ansible: not cloned: "), lines["ansible"])
        self.assertFalse(any(path.name in ("p2", "ansible") for path in self.repos.iterdir()))


class OriginTest(unittest.TestCase):
    """The clone URLs fleet_setup takes as one repository's."""

    URL = "https://dev.azure.com/acme/Shared%20Parts/_git/legacy"

    def test_the_forms_azure_devops_names_a_repository_by_are_one_repository(self):
        for origin in ("https://dev.azure.com/acme/Shared%20Parts/_git/legacy",
                       "https://Acme@dev.azure.com/ACME/shared parts/_git/Legacy/",
                       "https://me:token@dev.azure.com/acme/Shared%20Parts/_git/legacy.git",
                       "git@ssh.dev.azure.com:v3/acme/Shared%20Parts/legacy",
                       "ssh://git@ssh.dev.azure.com/v3/acme/Shared%20Parts/legacy.git/",
                       "ssh://git@ssh.dev.azure.com:22/v3/acme/Shared%20Parts/legacy",
                       "https://acme.visualstudio.com/Shared%20Parts/_git/legacy",
                       "https://acme@acme.visualstudio.com/DefaultCollection/Shared%20Parts/_git/legacy",
                       "acme@vs-ssh.visualstudio.com:v3/acme/Shared%20Parts/legacy"):
            with self.subTest(origin=origin):
                self.assertTrue(tools.same_repository(origin, self.URL))

    def test_another_organisation_project_or_repository_is_another_repository(self):
        for origin in ("https://dev.azure.com/acme/Shared%20Parts/_git/other",
                       "git@ssh.dev.azure.com:v3/acme/Tools/legacy",
                       "https://globex.visualstudio.com/Shared%20Parts/_git/legacy",
                       "https://dev.azure.com/acme/_git/legacy",
                       "https://git.example.com/acme/Shared%20Parts/_git/legacy",
                       "git@github.com:acme/legacy.git"):
            with self.subTest(origin=origin):
                self.assertFalse(tools.same_repository(origin, self.URL))

    def test_a_url_without_its_project_names_the_project_of_the_repositorys_name(self):
        self.assertTrue(tools.same_repository("https://dev.azure.com/acme/_git/Legacy",
                                              "git@ssh.dev.azure.com:v3/acme/legacy/legacy"))

    def test_another_host_compares_host_and_path_without_scheme_login_or_git(self):
        url = "https://git.example.com/team/tool.git"
        for origin in ("git@git.example.com:team/tool", "ssh://git@git.example.com/Team/Tool/",
                       "https://me:secret@git.example.com/team/tool"):
            with self.subTest(origin=origin):
                self.assertTrue(tools.same_repository(origin, url))
        self.assertFalse(tools.same_repository("https://git.example.com/team/other.git", url))
        self.assertTrue(tools.same_repository("/srv/git/p2.git/", "file:///srv/git/p2.git"))


if __name__ == "__main__":
    unittest.main()
