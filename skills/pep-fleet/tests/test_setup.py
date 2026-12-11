"""fleet_setup with fake brew, tailscale, docker, colima, gh, git-lfs and mise on a PATH of temporary directories."""

import os
import subprocess
import unittest

from tests.support import LOGIN, PINS, FleetCase, pepfleet, tools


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
        self.assertEqual(lines[-1], "mise install: failed: mise install exited 1: Failed to install "
                                    "core:java@temurin-25.0.4.1+1.0.LTS: HTTP status client error (404 Not Found)")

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

    def test_setup_is_for_macos(self):
        text, failed = tools.Fleet(self.store, platform="linux").call("fleet_setup", {})
        self.assertTrue(failed)
        self.assertTrue(text.startswith("fleet_setup supports macOS only, and this machine runs linux."))
        self.assertEqual(self.box.calls(), [])


if __name__ == "__main__":
    unittest.main()
