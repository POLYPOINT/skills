"""fleet_health, fleet_take_task, fleet_status, fleet_wait and fleet_release against the fake broker and the
fake GitHub."""

import collections
import fcntl
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest import mock

from tests.support import (CLAUDE, CODEX, HOOK, LOGIN, PINS, RELEASE, FakeBroker, FleetCase, Listener, load_script,
                           pepfleet, refused_port, run_hook, server, session_of, stamp, tools, usage)
from tests.test_usage import OPUS, Session, tokens

Usage = collections.namedtuple("Usage", "total used free")
PLENTY = Usage(500 * 10 ** 9, 300 * 10 ** 9, 200 * 10 ** 9)
# The checks of a ready machine, in their order.
READY = ["PASS tailnet", "PASS broker", "PASS versions", "PASS toolchain", "PASS docker", "PASS envs", "PASS env reach",
         "PASS disk", "PASS checkout", "PASS token", "PASS reference repos", "capabilities"]
# The plugin line of a server at 0.9.0 when Claude Code has installed 0.10.0, which sorts first as text.
NEWER_PLUGIN = ("WARN plugin: this session's MCP server runs pep-fleet 0.9.0, and Claude Code has installed 0.10.0; a "
                "new session loads 0.10.0")
HOURS = 3600
# How long a version older than its pin warns after the pin rose above it.
GRACE = 48 * HOURS


def utc(seconds: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(seconds))


def warning(tool: str, version: str, pinned: str, rose: int) -> str:
    """The versions part of a tool older than a pin that rose above it at rose, less than 48 hours ago."""
    return f"{tool} {version} (pinned {pinned}, the pin rose above it at {utc(rose)}: a FAIL from {utc(rose + GRACE)})"


def failing(tool: str, version: str, pinned: str, rose: int) -> str:
    """The versions part of a tool older than a pin that rose above it at rose, 48 hours ago or more."""
    return f"{tool} {version} (pinned {pinned}, the pin rose above it at {utc(rose)}: a FAIL since {utc(rose + GRACE)})"


def dated(when: int) -> dict:
    """git's environment for a commit with this committer time."""
    return {"GIT_COMMITTER_DATE": f"@{when} +0000"}


class HealthTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("tailscale", "docker", "claude", "codex", "mise")
        self.box.tailscale()
        self.box.docker_up()
        for tool, version in PINS.items():
            self.box.mise_installed(tool, version)
        self.box.reference_checkouts("p2", "ansible")
        patcher = mock.patch.object(tools.shutil, "disk_usage", return_value=PLENTY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def env_ports(self, *ports):
        """The ports env reach tries, in place of ssh's and Oracle's."""
        patcher = mock.patch.object(tools, "ENV_PORTS", ports)
        patcher.start()
        self.addCleanup(patcher.stop)

    def prints_version(self, tool, output):
        """What the fake tool answers to --version."""
        (self.box.root / "versions" / tool).write_text(output + "\n")

    def write_pins(self, **versions):
        """The checkout's _fleet/versions.json, pinning these versions."""
        pin = {tool: {"version": version} for tool, version in versions.items()}
        (self.box.checkout / "_fleet" / "versions.json").write_text(json.dumps(pin))

    def main_pins(self, hours_ago: float = 0, **versions) -> int:
        """A main, here and on GitHub, whose _fleet/versions.json pins these versions in a commit of hours_ago; that
        commit's committer time."""
        self.write_pins(**versions)
        when = int(time.time() - hours_ago * HOURS)
        self.box.git("commit", "-q", "-a", "-m", "other pins", cwd=self.box.checkout, env=dated(when))
        self.box.git("push", "-q", "origin", "main", cwd=self.box.checkout)
        return when

    def first_commit_time(self) -> int:
        """The committer time of main's first commit, whose pins are the installed versions."""
        return int(self.box.git("log", "-1", "--format=%ct", "--max-parents=0", "HEAD", cwd=self.box.checkout))

    def shallow_checkout(self, depth: int) -> None:
        """The checkout cloned again with the last depth commits of main only."""
        shutil.rmtree(self.box.checkout)
        self.box.git("clone", "-q", "--depth", str(depth), "file://" + str(self.box.github), str(self.box.checkout))

    def listening(self):
        listener = Listener()
        self.addCleanup(listener.close)
        return listener.port

    def health(self):
        text, failed = self.fleet.health()
        lines = self.lines(text)
        return {line.split(":", 1)[0]: line for line in lines}, lines, failed

    def test_an_operator_is_an_operator(self):
        self.broker.whoami.update(kind="operator")
        checks, lines, _ = self.health()
        self.assertIn(f"knows you as {LOGIN}, an operator", checks["PASS broker"], lines)

    def test_a_ready_machine_passes_every_line_in_order(self):
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual([line.split(":")[0] for line in lines], READY)
        self.assertIn(f"logged in as {LOGIN}", checks["PASS tailnet"])
        self.assertIn(f"{self.broker.url} knows you as {LOGIN}, a lender", checks["PASS broker"])
        self.assertIn("claude 2.1.334, codex 0.130.0 as pinned", checks["PASS versions"])
        self.assertEqual(checks["PASS toolchain"], "PASS toolchain: bun 1.4.0, java temurin-25.0.4.1+1.0.LTS, "
                                                   "mvnd 1.0.6, node 26.8.1 as the checkout pins")
        self.assertIn("200.0 GB free of 500.0 GB (40%)", checks["PASS disk"])
        self.assertIn("clean main at", checks["PASS checkout"])
        self.assertIn("a read token for acme/vinculum mints", checks["PASS token"])
        self.assertEqual(checks["PASS envs"], "PASS envs: GET /v1/donor/envs answers")
        self.assertEqual(checks["PASS env reach"], "PASS env reach: no tag:deploymate peer is online, so there is no "
                                                   "env VM to reach yet")
        repos = Path(os.environ["HOME"]) / "repos"
        self.assertEqual(checks["PASS reference repos"], f"PASS reference repos: p2 and ansible in {repos}")
        self.assertEqual(checks["capabilities"], "capabilities: docker, deploymate")

    def test_a_broker_without_env_routes_fails_envs_and_offers_no_deploymate(self):
        self.broker.refuse[("GET", "/v1/donor/envs")] = (503, "the broker runs no DeployMate envs: it runs without "
                                                               "-deploymate")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL envs"], "FAIL envs: GET /v1/donor/envs: the broker runs no DeployMate envs: it "
                                              "runs without -deploymate (HTTP 503)")
        self.assertIn("PASS env reach", checks)
        self.assertEqual(checks["capabilities"], "capabilities: docker")

    def test_an_env_that_answers_on_both_ports_passes_env_reach(self):
        self.env_ports(self.listening(), self.listening())
        self.box.tailscale(peers={"a": self.box.env_peer("env-x", "127.0.0.1"),
                                  "b": self.box.env_peer("fleet-host", "127.0.0.1", tags=("tag:fleet",))})
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        ssh, oracle = tools.ENV_PORTS
        self.assertEqual(checks["PASS env reach"], f"PASS env reach: env-x (127.0.0.1) answers on {ssh} and "
                                                   f"{oracle}")
        self.assertEqual(checks["capabilities"], "capabilities: docker, deploymate")

    def test_envs_that_answer_on_one_port_only_fail_env_reach_naming_how_many_were_tried(self):
        ssh, oracle = self.listening(), refused_port()
        self.env_ports(ssh, oracle)
        self.box.tailscale(peers={"a": self.box.env_peer("env-a"), "b": self.box.env_peer("env-b"),
                                  "c": self.box.env_peer("env-c", online=False)})
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL env reach"], f"FAIL env reach: none of the 2 tag:deploymate peers tried answers "
                                                   f"on both {ssh} and {oracle}: env-a (127.0.0.1): {oracle} "
                                                   f"Connection refused; env-b (127.0.0.1): {oracle} Connection "
                                                   "refused")
        self.assertEqual(checks["capabilities"], "capabilities: docker")

    def test_env_reach_tries_a_few_envs_at_once_within_its_timeout(self):
        # 192.0.2.0/24 is for documentation (RFC 5737): no host answers there, so each connect waits out its timeout.
        self.env_ports(22, 1521)
        peers = {str(n): self.box.env_peer(f"env-{n}", f"192.0.2.{n}") for n in range(1, 7)}
        self.box.tailscale(peers=peers)
        with mock.patch.object(tools, "REACH_SECONDS", 1):
            started = time.monotonic()
            checks, _, failed = self.health()
            took = time.monotonic() - started
        self.assertTrue(failed)
        self.assertTrue(checks["FAIL env reach"].startswith(
            "FAIL env reach: none of the 4 tag:deploymate peers tried, of 6 online, answers on both 22 and 1521: "),
            checks["FAIL env reach"])
        self.assertEqual(checks["FAIL env reach"].count("(192.0.2."), 4)
        self.assertLess(took, 6, "eight connects of 1 s each ran one after another")

    def test_a_tailnet_that_is_not_running_fails_env_reach(self):
        self.box.tailscale(backend="Stopped")
        checks, _, _ = self.health()
        self.assertEqual(checks["FAIL env reach"], "FAIL env reach: Tailscale is Stopped, so no env VM is in reach")
        self.assertEqual(checks["capabilities"], "capabilities: docker")

    def test_a_missing_reference_repo_warns_and_fails_no_health(self):
        shutil.rmtree(Path(os.environ["HOME"]) / "repos" / "ansible")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        repos = Path(os.environ["HOME"]) / "repos"
        self.assertEqual(checks["WARN reference repos"], f"WARN reference repos: p2 in {repos}; ansible missing in "
                                                         f"{repos}: run fleet_setup, which clones them with your own "
                                                         "git login, or give it your own checkouts in references; a "
                                                         "task that needs one hands back at that step")
        shutil.rmtree(repos / "p2")
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertTrue(checks["WARN reference repos"].startswith(f"WARN reference repos: p2 and ansible missing in "
                                                                  f"{repos}: run fleet_setup"))

    def test_a_pep_fleet_installed_newer_than_the_servers_warns_and_fails_no_health(self):
        self.runs_plugin("0.9.0")
        self.installed(self.install("0.10.0"))
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual([line.split(":")[0] for line in lines], [*READY[:-1], "WARN plugin", "capabilities"])
        self.assertEqual(checks["WARN plugin"], NEWER_PLUGIN)
        self.assertEqual(checks["capabilities"], "capabilities: docker, deploymate")

    def test_the_highest_install_beside_the_server_is_named(self):
        self.runs_plugin("0.9.0")
        elsewhere = self.cached_plugin("0.12.0", "other-skills")
        self.installed(self.install("0.10.0"), self.install("0.11.0"), self.install("0.10.1"),
                       self.install("0.12.0", elsewhere))
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertEqual(checks["WARN plugin"], "WARN plugin: this session's MCP server runs pep-fleet 0.9.0, and "
                                                "Claude Code has installed 0.11.0; a new session loads 0.11.0")

    def test_a_pep_fleet_installed_at_or_below_the_servers_version_gives_no_line(self):
        self.runs_plugin("0.10.0")
        for version in ("0.10.0", "0.9.0"):  # 0.9.0 sorts last as text
            with self.subTest(installed=version):
                self.installed(self.install(version))
                _, lines, failed = self.health()
                self.assertFalse(failed, "\n".join(lines))
                self.assertEqual([line.split(":")[0] for line in lines], READY)

    def test_a_list_of_installs_this_plugin_cannot_read_or_without_one_beside_the_server_gives_no_line(self):
        self.runs_plugin("0.9.0")
        newer = self.install("0.10.0")
        listed = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "plugins" / "installed_plugins.json"
        cases = {
            "no file": None,
            "not JSON": '{"version": 2, "plugins": {"pep-fleet@polypoint-skills": [',
            "a JSON list": [newer],
            "plugins a list": {"version": 2, "plugins": [newer]},
            "one install, not a list": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": newer}},
            "an install a list": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [list(newer.values())]}},
            "no installPath": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                {name: value for name, value in newer.items() if name != "installPath"}]}},
            "a relative installPath": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                {**newer, "installPath": "plugins/cache/polypoint-skills/pep-fleet/0.10.0"}]}},
            "a NUL in installPath": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                {**newer, "installPath": newer["installPath"] + "\0"}]}},
            "a version number": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [{**newer, "version": 10}]}},
            "no version": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                {name: value for name, value in newer.items() if name != "version"}]}},
            "another plugin's key": {"version": 2, "plugins": {"pep-fleet-beta@polypoint-skills": [newer]}},
            "another cache folder": {"version": 2, "plugins": {"pep-fleet@other-skills": [
                self.install("0.10.0", self.cached_plugin("0.10.0", "other-skills"))]}},
            "a folder in its place": "folder",
            "nested deeper than the JSON parser goes": "[" * 100000,
            "a version part longer than int() reads": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                {**newer, "version": "1" * 5000 + ".0.0"}]}},  # int() reads 4300 digits by default
        }
        for case, listing in cases.items():
            with self.subTest(case):
                if listed.is_dir():
                    listed.rmdir()
                listed.unlink(missing_ok=True)
                if listing == "folder":
                    listed.mkdir(parents=True)
                elif listing is not None:
                    self.installed_plugins(listing)
                _, lines, failed = self.health()
                self.assertFalse(failed, "\n".join(lines))
                self.assertEqual([line.split(":")[0] for line in lines], READY)

    def test_a_server_run_from_outside_a_plugin_cache_finds_no_install_beside_it(self):
        self.installed(self.install("99.0.0"))
        _, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual([line.split(":")[0] for line in lines], READY)

    def test_with_a_plugin_cache_dir_set_the_installs_listed_in_that_plugins_root_are_read(self):
        for root in (str(self.box.root / "plugin-cache"), "~/plugin-cache"):
            with self.subTest(root), mock.patch.dict(os.environ, {"CLAUDE_CODE_PLUGIN_CACHE_DIR": root}):
                self.runs_plugin("0.9.0")
                self.installed(self.install("0.10.0"))
                checks, lines, failed = self.health()
                self.assertFalse(failed, "\n".join(lines))
                self.assertEqual(checks["WARN plugin"], NEWER_PLUGIN)

    def test_with_a_plugin_cache_dir_set_the_config_folders_list_of_installs_is_not_read(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_PLUGIN_CACHE_DIR": str(self.box.root / "plugin-cache")}):
            self.runs_plugin("0.9.0")
            listed = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "plugins" / "installed_plugins.json"
            listed.parent.mkdir(parents=True)
            listed.write_text(json.dumps({"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                self.install("0.10.0")]}}))
            _, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual([line.split(":")[0] for line in lines], READY)

    def own(self, name: str) -> Path:
        """A git checkout of the developer's own outside ~/repos."""
        path = self.box.root / "own" / name
        self.box.git("init", "-q", str(path))
        return path

    def test_a_recorded_checkout_is_found_before_repos_and_each_recorded_one_is_named(self):
        p2, pdx = self.own("p2"), self.own("pdx")
        pepfleet.save_config(references={"p2": str(p2), "pdx": str(pdx)})
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        repos = Path(os.environ["HOME"]) / "repos"
        self.assertEqual(checks["PASS reference repos"], f"PASS reference repos: p2 at {p2}; pdx at {pdx}; ansible "
                                                         f"in {repos}")

    def test_a_recorded_checkout_that_is_gone_warns_and_falls_back_to_repos(self):
        gone = self.box.root / "own" / "p2"
        pepfleet.save_config(references={"p2": str(gone)})
        repos = Path(os.environ["HOME"]) / "repos"
        stale = f"the recorded p2 checkout {gone} is no git checkout: give fleet_setup its path in references again, " \
                'or "" to forget it'
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertEqual(checks["WARN reference repos"], f"WARN reference repos: p2 and ansible in {repos}; {stale}")
        shutil.rmtree(repos / "p2")
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertTrue(checks["WARN reference repos"].startswith(f"WARN reference repos: ansible in {repos}; {stale}; "
                                                                  f"p2 missing in {repos}: run fleet_setup"),
                        checks["WARN reference repos"])

    def test_any_recorded_repo_that_is_gone_falls_back_to_repos(self):
        gone = self.box.root / "own" / "pdx"
        pepfleet.save_config(references={"pdx": str(gone)})
        repos = Path(os.environ["HOME"]) / "repos"
        self.box.git("init", "-q", str(repos / "pdx"))
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertEqual(checks["WARN reference repos"], f"WARN reference repos: p2 and ansible and pdx in {repos}; "
                                                         f"the recorded pdx checkout {gone} is no git checkout: give "
                                                         'fleet_setup its path in references again, or "" to forget it')

    def test_a_recorded_linked_worktree_whose_repository_moved_warns(self):
        clone = self.own("p2-main")
        self.box.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=clone)
        linked = self.box.root / "own" / "p2"
        self.box.git("worktree", "add", "-q", str(linked), cwd=clone)
        clone.rename(self.box.root / "own" / "p2-moved")  # its .git file names metadata no longer there
        pepfleet.save_config(references={"p2": str(linked)})
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertIn(f"the recorded p2 checkout {linked} is no git checkout", checks["WARN reference repos"])

    def test_a_tailnet_login_the_broker_does_not_see_fails(self):
        self.box.tailscale(login="someone@example.org")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertIn(f"logged in as someone@example.org, but the broker sees {LOGIN}", checks["FAIL tailnet"])

    def test_a_stopped_tailnet_and_an_unreachable_broker_fail(self):
        self.box.tailscale(backend="Stopped")
        self.broker.close()
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertIn("Tailscale is Stopped", checks["FAIL tailnet"])
        self.assertIn("does not answer", checks["FAIL broker"])
        self.assertIn("GET /v1/donor/envs: the broker at", checks["FAIL envs"])
        self.assertIn("does not answer", checks["FAIL envs"])
        self.assertIn("FAIL token", checks)
        self.assertEqual(checks["capabilities"], "capabilities: docker")

    def test_no_codex_passes_and_says_where_the_codex_review_goes(self):
        os.unlink(self.box.fakes / "codex")
        checks, _, failed = self.health()
        self.assertFalse(failed)
        self.assertIn("claude 2.1.334 as pinned; no codex, so a task's Codex review goes back to the fleet",
                      checks["PASS versions"])

    def test_a_claude_newer_than_its_pin_passes_and_names_both(self):
        self.prints_version("claude", "2.1.400 (Claude Code)")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS versions"], "PASS versions: claude 2.1.400 (newer than the pinned 2.1.334), "
                                                  "codex 0.130.0 as pinned")

    def test_a_codex_newer_than_its_pin_passes_and_names_both(self):
        self.prints_version("codex", "codex-cli 0.131.0")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS versions"], "PASS versions: codex 0.131.0 (newer than the pinned 0.130.0), "
                                                  "claude 2.1.334 as pinned")

    def test_a_newer_claude_without_codex_passes_and_keeps_the_codex_note(self):
        self.prints_version("claude", "2.1.400 (Claude Code)")
        os.unlink(self.box.fakes / "codex")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS versions"], "PASS versions: claude 2.1.400 (newer than the pinned 2.1.334); no "
                                                  "codex, so a task's Codex review goes back to the fleet")

    def test_a_newer_version_that_sorts_first_as_text_passes(self):
        self.main_pins(claude="2.1.99", codex="0.99.0")
        self.prints_version("claude", "2.1.100 (Claude Code)")
        self.prints_version("codex", "codex-cli 0.100.0")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS versions"], "PASS versions: claude 2.1.100 (newer than the pinned 2.1.99), "
                                                  "codex 0.100.0 (newer than the pinned 0.99.0)")

    def test_an_older_version_that_sorts_last_as_text_fails(self):
        self.main_pins(100, claude="2.1.99", codex="0.99.0")
        rose = self.main_pins(49, claude="2.1.100", codex="0.100.0")
        self.prints_version("claude", "2.1.99 (Claude Code)")
        self.prints_version("codex", "codex-cli 0.99.0")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: " + failing("claude", "2.1.99", "2.1.100", rose)
                         + "; " + failing("codex", "0.99.0", "0.100.0", rose))

    def test_versions_older_than_pins_that_rose_47_hours_ago_warn_and_fail_no_health(self):
        rose = self.main_pins(47, claude="2.1.335", codex="0.130.1")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", rose)
                         + "; " + warning("codex", CODEX, "0.130.1", rose))
        self.assertEqual([line.split(":")[0] for line in lines][:4],
                         ["PASS tailnet", "PASS broker", "WARN versions", "PASS toolchain"])

    def test_versions_older_than_pins_that_rose_49_hours_ago_fail(self):
        rose = self.main_pins(49, claude="2.1.335", codex="0.130.1")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: " + failing("claude", CLAUDE, "2.1.335", rose)
                         + "; " + failing("codex", CODEX, "0.130.1", rose))

    def test_a_versions_line_fails_from_the_minute_it_names(self):
        now = int(time.time()) // 60 * 60 + 15
        rose = now - GRACE + 30  # 45 s into its minute, so the line's FAIL time is in now's minute, 15 s before now
        self.write_pins(claude="2.1.335")
        self.box.git("commit", "-q", "-a", "-m", "raise the pin", cwd=self.box.checkout, env=dated(rose))
        with mock.patch.object(tools.time, "time", return_value=now):
            row = tools.behind_pin(self.box.checkout, "claude", CLAUDE, "2.1.335")
        self.assertEqual(row, ("FAIL", failing("claude", CLAUDE, "2.1.335", rose)))

    def test_the_window_counts_from_the_first_rise_past_the_installed_version_not_the_latest(self):
        rose = self.main_pins(60, claude="2.1.335", codex="0.130.1")
        self.main_pins(1, claude="2.1.336", codex="0.130.2")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: " + failing("claude", CLAUDE, "2.1.336", rose)
                         + "; " + failing("codex", CODEX, "0.130.2", rose))

    def test_the_window_starts_at_the_merge_that_raised_the_pin_not_at_the_branch_commit(self):
        checkout = self.box.checkout
        self.box.git("checkout", "-q", "-b", "raise-pins", cwd=checkout)
        self.write_pins(claude="2.1.335", codex="0.130.1")
        self.box.git("commit", "-q", "-a", "-m", "raise the pins", cwd=checkout,
                     env=dated(int(time.time()) - 49 * HOURS))
        self.box.git("checkout", "-q", "main", cwd=checkout)
        merged = int(time.time()) - 47 * HOURS
        self.box.git("merge", "-q", "--no-ff", "-m", "Merge raise-pins", "raise-pins", cwd=checkout, env=dated(merged))
        self.box.git("push", "-q", "origin", "main", cwd=checkout)
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", merged)
                         + "; " + warning("codex", CODEX, "0.130.1", merged))

    def test_a_rise_in_a_signed_commit_warns_where_git_log_shows_signatures(self):
        key = self.box.root / "signing"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True, timeout=60)
        for name, value in (("gpg.format", "ssh"), ("user.signingKey", f"{key}.pub"), ("commit.gpgSign", "true"),
                            ("log.showSignature", "true")):
            self.box.git("config", "--global", name, value)
        rose = self.main_pins(47, claude="2.1.335", codex="0.130.1")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", rose)
                         + "; " + warning("codex", CODEX, "0.130.1", rose))

    def test_each_tool_counts_from_its_own_rise_and_a_failing_one_fails_the_line(self):
        codex_rose = self.main_pins(49, claude=CLAUDE, codex="0.130.1")
        claude_rose = self.main_pins(47, claude="2.1.335", codex="0.130.1")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: " + failing("codex", CODEX, "0.130.1", codex_rose)
                         + "; " + warning("claude", CLAUDE, "2.1.335", claude_rose))

    def test_the_walk_stops_at_the_first_commit_that_pins_at_or_below_the_installed_version(self):
        self.main_pins(100, claude="2.1.300", codex="0.120.0")
        self.main_pins(90, claude="2.1.310", codex="0.125.0")
        self.main_pins(80, claude=CLAUDE, codex=CODEX)
        rose = self.main_pins(47, claude="2.1.335", codex="0.130.1")
        head, below = self.box.git("rev-parse", "HEAD", "HEAD~1", cwd=self.box.checkout).split()
        with mock.patch.object(tools, "pins_at", wraps=tools.pins_at) as read:
            checks, _, _ = self.health()
        self.assertEqual([call.args[1] for call in read.call_args_list], [head, below, head, below])
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", rose)
                         + "; " + warning("codex", CODEX, "0.130.1", rose))

    def test_a_claude_older_than_the_pin_of_the_first_commit_warns_from_that_commit(self):
        self.prints_version("claude", "2.1.333 (Claude Code)")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"],
                         "WARN versions: " + warning("claude", "2.1.333", CLAUDE, self.first_commit_time()))

    def test_a_codex_older_than_the_pin_of_the_first_commit_warns_from_that_commit(self):
        self.prints_version("codex", "codex-cli 0.129.0")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"],
                         "WARN versions: " + warning("codex", "0.129.0", CODEX, self.first_commit_time()))

    def test_an_older_codex_beside_a_newer_claude_fails_and_names_both(self):
        rose = self.main_pins(49, claude=CLAUDE, codex="0.130.1")
        self.prints_version("claude", "2.1.400 (Claude Code)")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: " + failing("codex", CODEX, "0.130.1", rose)
                         + "; claude 2.1.400 (newer than the pinned 2.1.334)")

    def test_an_older_claude_beside_no_codex_warns_and_keeps_the_codex_note(self):
        rose = self.main_pins(1, claude="2.1.335", codex=CODEX)
        os.unlink(self.box.fakes / "codex")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", rose)
                         + "; no codex, so a task's Codex review goes back to the fleet")

    def test_a_history_git_cannot_read_fails_and_names_why(self):
        self.main_pins(1, claude="2.1.335", codex="0.130.1")
        checkout = self.box.checkout
        os.rename(checkout / ".git", self.box.root / "moved-git")
        os.environ["GIT_CEILING_DIRECTORIES"] = str(checkout.parent)
        checks, _, failed = self.health()
        self.assertTrue(failed)
        why = rf"but git log in {re.escape(str(checkout))} failed: fatal: [^;]+"
        self.assertRegex(checks["FAIL versions"], rf"^FAIL versions: claude {re.escape(CLAUDE)} \(pinned 2\.1\.335, "
                                                  rf"{why}\); codex {re.escape(CODEX)} \(pinned 0\.130\.1, {why}\)$")

    def test_a_pin_only_the_working_tree_raises_fails_as_no_commit_dates_its_rise(self):
        self.write_pins(claude="2.1.335", codex="0.130.1")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"],
                         f"FAIL versions: claude {CLAUDE} (pinned 2.1.335, but HEAD's _fleet/versions.json pins "
                         f"{CLAUDE}, so no commit dates the rise); codex {CODEX} (pinned 0.130.1, but HEAD's "
                         f"_fleet/versions.json pins {CODEX}, so no commit dates the rise)")

    def test_a_shallow_history_that_ends_with_the_pin_above_fails_within_the_window(self):
        rose = self.main_pins(1, claude="2.1.335", codex="0.130.1")
        self.shallow_checkout(1)
        checkout = self.box.checkout
        head = self.box.git("rev-parse", "--short=9", "HEAD", cwd=checkout)
        ends = (f"but {checkout} is a shallow clone whose history ends at {head} of {utc(rose)} with the pin above "
                f"it already: run git -C {checkout} fetch --unshallow")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], f"FAIL versions: claude {CLAUDE} (pinned 2.1.335, {ends}); codex "
                                                  f"{CODEX} (pinned 0.130.1, {ends})")

    def test_a_shallow_history_that_ends_with_the_pin_above_past_the_window_fails(self):
        rose = self.main_pins(49, claude="2.1.335", codex="0.130.1")
        self.shallow_checkout(1)
        checks, _, failed = self.health()
        self.assertTrue(failed)
        since = f"the pin rose above it at {utc(rose)} or before: a FAIL since {utc(rose + GRACE)}"
        self.assertEqual(checks["FAIL versions"], f"FAIL versions: claude {CLAUDE} (pinned 2.1.335, {since}); codex "
                                                  f"{CODEX} (pinned 0.130.1, {since})")

    def test_a_shallow_history_that_reaches_a_pin_at_the_installed_version_warns(self):
        self.main_pins(100, claude=CLAUDE, codex=CODEX)
        rose = self.main_pins(1, claude="2.1.335", codex="0.130.1")
        self.shallow_checkout(2)
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["WARN versions"], "WARN versions: " + warning("claude", CLAUDE, "2.1.335", rose)
                         + "; " + warning("codex", CODEX, "0.130.1", rose))

    def test_a_prerelease_of_the_pinned_version_is_not_newer_and_fails(self):
        self.prints_version("codex", "codex-cli 0.130.0-alpha.1")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: codex 0.130.0-alpha.1 (pinned 0.130.0)")

    def test_a_version_newer_than_a_pinned_prerelease_build_passes(self):
        self.main_pins(claude="2.1.334", codex="0.130.0-alpha.1+build.2")
        self.prints_version("codex", "codex-cli 0.131.0")
        checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS versions"], "PASS versions: codex 0.131.0 (newer than the pinned "
                                                  "0.130.0-alpha.1+build.2), claude 2.1.334 as pinned")

    def test_a_version_that_cannot_be_read_fails(self):
        self.prints_version("claude", "Claude Code")
        (self.box.root / "versions" / "codex").unlink()  # codex --version exits 1
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: claude unreadable (pinned 2.1.334); codex "
                                                  "unreadable (pinned 0.130.0)")

    def test_another_programs_version_beside_the_tools_own_is_not_read(self):
        launcher = "Now using node v22.18.0 (npm v10.9.2)"
        first = self.first_commit_time()
        for tool, own, line in (
                ("claude", "2.1.333 (Claude Code)", "WARN versions: " + warning("claude", "2.1.333", CLAUDE, first)),
                ("claude", "", "FAIL versions: claude unreadable (pinned 2.1.334)"),
                ("claude", "2.1.334 (Claude Code)", "PASS versions: claude 2.1.334, codex 0.130.0 as pinned"),
                ("codex", "codex-cli 0.129.0", "WARN versions: " + warning("codex", "0.129.0", CODEX, first)),
                ("codex", "", "FAIL versions: codex unreadable (pinned 0.130.0)"),
                ("codex", "codex-cli 0.130.0", "PASS versions: claude 2.1.334, codex 0.130.0 as pinned")):
            with self.subTest(tool=tool, own=own):
                self.prints_version("claude", "2.1.334 (Claude Code)")
                self.prints_version("codex", "codex-cli 0.130.0")
                self.prints_version(tool, f"{launcher}\n{own}")
                checks, _, _ = self.health()
                self.assertIn(line, checks.values())

    def test_a_missing_claude_fails(self):
        os.unlink(self.box.fakes / "claude")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: claude missing (pinned 2.1.334)")

    def test_a_missing_claude_without_a_pin_fails(self):
        self.main_pins(codex="0.130.0")
        os.unlink(self.box.fakes / "claude")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL versions"], "FAIL versions: claude missing (pinned None)")

    def test_a_pin_that_cannot_be_read_fails(self):
        pins, codex = self.box.checkout / "_fleet" / "versions.json", {"codex": {"version": "0.130.0"}}
        for name, claude, shown in (("no entry", {}, "None"),
                                    ("no version", {"claude": {}}, "None"),
                                    ("an entry that is no object", {"claude": "2.1.334"}, "None"),
                                    ("a number", {"claude": {"version": 2.1}}, "2.1"),
                                    ("a word", {"claude": {"version": "latest"}}, "latest"),
                                    ("a version with more behind it", {"claude": {"version": "2.1.1 or so"}},
                                     "2.1.1 or so")):
            with self.subTest(name):
                pins.write_text(json.dumps({**claude, **codex}))
                checks, _, _ = self.health()
                self.assertEqual(checks["FAIL versions"], f"FAIL versions: claude 2.1.334 (pinned {shown})")

    def test_a_pin_file_that_cannot_be_read_fails(self):
        pins = self.box.checkout / "_fleet" / "versions.json"
        for name, text in (("not JSON", "{broken"), ("no object", "[]"), ("no file", None)):
            with self.subTest(name):
                pins.unlink() if text is None else pins.write_text(text)
                checks, _, _ = self.health()
                self.assertEqual(checks["FAIL versions"], f"FAIL versions: no _fleet/versions.json in "
                                                          f"{self.box.checkout}: run fleet_setup")

    def test_the_toolchain_runs_mise_in_the_checkout(self):
        self.health()
        mise = [call for call in self.box.calls() if call[0] == "mise"]
        self.assertEqual(mise, [["mise", "ls", "--current", "--json", str(self.box.checkout), None]])

    def test_a_tool_off_the_checkouts_pin_fails_naming_each(self):
        shutil.rmtree(self.box.mise_home("node", PINS["node"]))
        self.box.mise_installed("node", "26.8.0")
        shutil.rmtree(self.box.mise_home("java", PINS["java"]))
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL toolchain"], "FAIL toolchain: java temurin-25.0.4.1+1.0.LTS not installed: run "
                                                   "fleet_setup; node 26.8.1 not installed: run fleet_setup")

    def test_a_tool_a_variable_sets_over_the_checkouts_pin_fails(self):
        self.box.mise_installed("node", "26.8.0")
        with mock.patch.dict(os.environ, {"MISE_NODE_VERSION": "26.8.0"}):
            checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL toolchain"], "FAIL toolchain: node 26.8.0 set by MISE_NODE_VERSION, which "
                                                   "overrides the checkout's pin: unset it")

    def test_a_variable_under_an_alias_of_a_pinned_tool_fails(self):
        self.box.mise_installed("node", "26.8.0")
        with mock.patch.dict(os.environ, {"MISE_NODEJS_VERSION": "26.8.0"}):
            checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL toolchain"], "FAIL toolchain: node 26.8.0 set by MISE_NODEJS_VERSION, which "
                                                   "overrides the checkout's pin: unset it")

    def test_a_tool_a_variable_sets_that_the_checkout_does_not_pin_passes(self):
        with mock.patch.dict(os.environ, {"MISE_PYTHON_VERSION": "3.13.1"}):
            checks, lines, failed = self.health()
        self.assertFalse(failed, "\n".join(lines))
        self.assertEqual(checks["PASS toolchain"], "PASS toolchain: bun 1.4.0, java temurin-25.0.4.1+1.0.LTS, "
                                                   "mvnd 1.0.6, node 26.8.1 as the checkout pins")

    def test_a_pinned_tool_mise_does_not_activate_fails(self):
        (self.box.root / "mise-inactive").write_text("mvnd\n")
        checks, _, _ = self.health()
        self.assertEqual(checks["FAIL toolchain"], f"FAIL toolchain: mvnd 1.0.6 installed but not active in "
                                                   f"{self.box.checkout}")

    def test_a_checkout_without_pins_fails_and_says_to_pull_main(self):
        self.box.git("rm", "-q", ".tool-versions", cwd=self.box.checkout)
        self.box.git("commit", "-q", "-m", "no pins", cwd=self.box.checkout)
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertEqual(checks["FAIL toolchain"], f"FAIL toolchain: {self.box.checkout} pins no tool for mise: pull "
                                                   "main there, then run fleet_setup")

    def test_without_mise_the_toolchain_fails(self):
        os.unlink(self.box.fakes / "mise")
        checks, _, _ = self.health()
        self.assertEqual(checks["FAIL toolchain"], "FAIL toolchain: mise is not installed: run fleet_setup")

    def test_a_mise_that_fails_gives_its_error_line(self):
        (self.box.root / "mise-fails").touch()
        checks, _, _ = self.health()
        self.assertEqual(checks["FAIL toolchain"], "FAIL toolchain: mise ls --current exited 1: Failed to install "
                                                   "core:java@temurin-25.0.4.1+1.0.LTS: HTTP status client error (404 "
                                                   "Not Found)")

    def test_without_docker_the_line_fails_and_docker_is_not_offered(self):
        os.unlink(self.box.root / "docker-up")
        checks, _, failed = self.health()
        self.assertTrue(failed)
        self.assertIn("FAIL docker", checks)
        self.assertEqual(checks["capabilities"], "capabilities: deploymate")
        self.broker.refuse[("GET", "/v1/donor/envs")] = (503, "no envs")
        checks, _, _ = self.health()
        self.assertEqual(checks["capabilities"], "capabilities: none")

    def test_little_disk_fails_at_the_fleets_floor(self):
        with mock.patch.object(tools.shutil, "disk_usage", return_value=Usage(500 * 10 ** 9, 0, 49_990_000_000)):
            checks, _, _ = self.health()
        self.assertIn("49.9 GB free of 500.0 GB (10%), under the floor of 50 GB", checks["FAIL disk"])

    def test_a_checkout_off_main_or_dirty_fails(self):
        self.box.git("checkout", "-q", "-b", "elsewhere", cwd=self.box.checkout)
        (self.box.checkout / "README.md").write_text("changed\n")
        checks, _, _ = self.health()
        self.assertIn("on elsewhere, not main; uncommitted changes to tracked files", checks["FAIL checkout"])


class TakeTaskTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        self.box.docker_up()
        self.title = f"{self.broker.titles[7]} (https://example.com/issues/7)"  # as #7's first line names it

    def take(self, **arguments):
        return self.fleet.call("fleet_take_task", arguments)

    def worktree(self, issue, name):
        return self.box.checkout.parent / f"work-{issue}-{name}"

    def test_a_named_issue_is_claimed_named_and_gets_its_worktree_push_url_and_key(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        claim = self.broker.seen("POST", "/v1/donor/claims/7")
        self.assertEqual(claim[0]["query"], {"named": "true"})
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next"), [])
        title = self.broker.seen("GET", "/repos/acme/vinculum/issues/7")
        self.assertEqual(title[0]["authorization"], "Bearer tok-7-1")
        branch = "7-pep-a-tidy-up-of-the-dienste-popup-which"
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.box.git("symbolic-ref", "--short", "HEAD", cwd=worktree), branch)
        main = self.box.git("rev-parse", "origin/main", cwd=self.box.checkout)
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), main)
        self.assertEqual(self.box.git("config", "--get", "remote.origin.pushurl", cwd=worktree), "pepfleet::7")
        with self.assertRaises(AssertionError):
            self.box.git("config", "--get", "remote.origin.pushurl", cwd=self.box.checkout)
        lfs = "https://pep-fleet.invalid/7"
        lines = self.box.git("config", "--worktree", "--get-regexp", r"^lfs\.", cwd=worktree).splitlines()
        self.assertEqual(dict(line.split(" ", 1) for line in lines), {
            "lfs.pushurl": lfs, f"lfs.{lfs}.standalonetransferagent": "pepfleet", f"lfs.{lfs}.locksverify": "false",
            "lfs.customtransfer.pepfleet.path": "git-lfs-pepfleet", "lfs.customtransfer.pepfleet.concurrent": "false",
            "lfs.allowincompletepush": "true"})
        with self.assertRaises(AssertionError):
            self.box.git("config", "--get", "lfs.pushurl", cwd=self.box.checkout)
        key = pepfleet.key_file(7)
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
        self.assertTrue(key.with_name("7.pub").read_text().startswith("ssh-ed25519 "))
        record = pepfleet.read_claim(7)
        self.assertEqual({k: record[k] for k in ("issue", "branch", "worktree", "key", "holder", "session",
                                                 "base_branch")},
                         {"issue": 7, "branch": branch, "worktree": str(worktree), "key": str(key),
                          "holder": "claude/donor-dev", "session": session_of(7), "base_branch": "main"})
        self.assertGreater(pepfleet.renew_file(7).stat().st_mtime, time.time() + pepfleet.RENEW_EVERY - 60)
        self.assertIn(f"worktree: {worktree} on {branch}, from origin/main\ntoolchain: mise install done in the "
                      "worktree\n", text)

    def test_the_prompt_is_the_dispatchers_with_the_claims_session(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(text.splitlines()[-1], f"Start Claude Code in {worktree} and say: Run task #7 with the "
                                                f"`task` skill. Your claim session id is {session_of(7)}.")

    def test_a_pep_fleet_installed_newer_than_the_servers_is_named_ahead_of_the_last_lines(self):
        self.runs_plugin("0.9.0")
        self.installed(self.install("0.10.0"))
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(text.splitlines()[-5:], [
            "pushes: `git push origin 7-pep-a-tidy-up-of-the-dienste-popup-which` goes through the broker; "
            "`--force-with-lease` forces",
            f"SSH key: {pepfleet.key_file(7)}",
            NEWER_PLUGIN,
            "",
            f"Start Claude Code in {worktree} and say: Run task #7 with the `task` skill. Your claim session id is "
            f"{session_of(7)}."])

    def test_a_pep_fleet_installed_below_the_servers_version_is_not_named(self):
        self.runs_plugin("0.10.0")
        self.installed(self.install("0.9.0"))
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertNotIn("plugin", text)
        self.assertEqual(text.splitlines()[-3:-1], [f"SSH key: {pepfleet.key_file(7)}", ""])

    def test_a_list_of_installs_this_plugin_cannot_read_fails_no_take(self):
        self.runs_plugin("0.9.0")
        cases = {"nested deeper than the JSON parser goes": "[" * 100000,
                 "a version part longer than int() reads": {"version": 2, "plugins": {"pep-fleet@polypoint-skills": [
                     self.install("1" * 5000 + ".0.0", self.cached_plugin("0.10.0"))]}}}
        for case, listing in cases.items():  # the first takes #7, the second renews that claim
            with self.subTest(case):
                self.installed_plugins(listing)
                text, failed = self.take(issue=7)
                self.assertFalse(failed, text)
                self.assertNotIn("plugin", text)
                self.assertEqual(text.splitlines()[-3:-1], [f"SSH key: {pepfleet.key_file(7)}", ""])
                self.assertIn(7, self.broker.claims)
                self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])

    def base_branch(self, name):
        """A branch name on GitHub, one commit on top of main, as the base branch of #7; its sha."""
        self.broker.bases[7] = name
        return self.box.github_branch(name, {"base.txt": f"{name}\n"})

    def test_the_worktree_starts_from_the_issues_base_branch(self):
        base = self.base_branch("feature/planblatt")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), base)
        self.assertIn("from origin/feature/planblatt", text)
        self.assertEqual(pepfleet.read_claim(7)["base_branch"], "feature/planblatt")

    def test_a_checkout_cloned_over_ssh_takes_from_its_origin_and_keeps_its_credentials(self):
        ssh = "git@github.com:acme/vinculum.git"
        self.box.git("remote", "set-url", "origin", ssh, cwd=self.box.checkout)
        # git reaches the fake GitHub for the SSH URL, as the developer's key reaches github.com.
        self.box.git("config", f"url.file://{self.box.github}.insteadOf", ssh, cwd=self.box.checkout)
        base = self.base_branch("feature/planblatt")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), base)
        self.assertEqual(self.box.git("config", "--get", "remote.origin.pushurl", cwd=worktree), "pepfleet::7")
        self.assertTrue(text.endswith(f"Your claim session id is {session_of(7)}."), text)
        self.assertEqual(self.box.git("config", "--get", "remote.origin.url", cwd=self.box.checkout), ssh)
        with self.assertRaises(AssertionError):
            self.box.git("config", "--get-regexp", r"^credential\.|^lfs\.", cwd=self.box.checkout)

    def test_a_branch_the_base_branch_holds_is_merged_work_not_an_earlier_attempt(self):
        merged = self.box.github_branch("7-merged-attempt", {"work.txt": "merged\n"})
        self.broker.bases[7] = "feature/planblatt"
        self.box.git("-C", str(self.box.github), "branch", "feature/planblatt", merged)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.box.git("symbolic-ref", "--short", "HEAD", cwd=worktree),
                         "7-pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), merged)
        self.assertIn("from origin/feature/planblatt", text)

    def test_a_base_branch_origin_lacks_fails_the_take_and_releases_the_claim(self):
        self.broker.bases[7] = "feature/gone"
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("claimed #7, then failed: origin has no branch feature/gone, the issue's base branch", text)
        self.assertIn("released the claim again", text)
        self.assertNotIn(7, self.broker.claims)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(any(self.box.checkout.parent.glob("work-7-*")))

    def test_a_broker_without_a_session_is_too_old_and_the_claim_is_released(self):
        self.broker.omit = {"session", "base_branch", "result"}
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("names no claim session", text)
        self.assertIn("the broker is older than this plugin", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(any(self.box.checkout.parent.glob("work-7-*")))

    def test_a_broker_without_a_result_keeps_a_claim_this_machine_held(self):
        self.assertFalse(self.take(issue=7)[1])
        self.broker.omit = {"session", "base_branch", "result"}
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("renewed your claim on #7, then failed", text)
        self.assertIn("the broker is older than this plugin", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)
        self.assertIsNotNone(pepfleet.read_claim(7))
        self.assertTrue(pepfleet.key_file(7).exists())

    def test_a_broker_without_a_base_branch_starts_from_main(self):
        self.broker.omit = {"base_branch"}
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertIn("from origin/main", text)
        self.assertEqual(pepfleet.read_claim(7)["base_branch"], "main")

    def test_a_new_claim_gets_a_fresh_key_pair_in_place_of_a_leftover_one(self):
        key = pepfleet.key_file(7)
        key.write_text("left over\n")
        key.with_name("7.pub").write_text("ssh-ed25519 left over\n")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertNotEqual(key.read_text(), "left over\n")
        self.assertTrue(key.with_name("7.pub").read_text().startswith("ssh-ed25519 AAAA"))

    def test_a_renewed_claim_keeps_its_key_pair(self):
        self.assertFalse(self.take(issue=7)[1])
        key = pepfleet.key_file(7)
        pair = key.read_text(), key.with_name("7.pub").read_text()
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual((key.read_text(), key.with_name("7.pub").read_text()), pair)

    def test_a_renewed_claim_without_a_key_on_this_machine_gets_one(self):
        self.broker.claims.add(7)  # the claim a session on another machine took
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertTrue(pepfleet.key_file(7).with_name("7.pub").read_text().startswith("ssh-ed25519 "))

    def test_a_failure_after_renewing_a_claim_keeps_it_though_this_machine_has_no_record(self):
        self.broker.claims.add(7)
        self.broker.bases[7] = "feature/gone"
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("renewed your claim on #7, then failed: origin has no branch feature/gone", text)
        self.assertIn("with no record of it here a session on another machine may be at work on it, whose claim a "
                      "fleet_release here ends too; take it again", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def test_the_worktree_gets_its_toolchain_installed(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = pepfleet.read_claim(7)["worktree"]
        self.assertEqual([call for call in self.box.calls() if call[0] == "mise"],
                         [["mise", "install", worktree, "1"]])
        self.assertTrue(self.box.mise_home("java", PINS["java"]).is_dir())

    def test_a_worktree_without_a_webapps_package_json_gets_no_node_modules_step(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertNotIn("node_modules", text)
        self.assertEqual([call[0] for call in self.box.calls() if call[0] in ("bun", "cp")], [])

    def test_a_failed_toolchain_install_releases_the_claim_with_mises_message(self):
        (self.box.root / "mise-fails").touch()
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(text, f"claimed #7, then failed: no toolchain in {worktree}: mise install exited 1: Failed "
                               "to install core:java@temurin-25.0.4.1+1.0.LTS: HTTP status client error (404 Not "
                               f"Found). released the claim again. The worktree {worktree} stays.")
        self.assertNotIn(7, self.broker.claims)
        self.assertIsNone(pepfleet.read_claim(7))

    def test_without_mise_no_task_is_claimed(self):
        os.unlink(self.box.fakes / "mise")
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertEqual(text, "mise is not installed, and the task's worktree needs its toolchain: run fleet_setup "
                               "first")
        self.assertEqual(self.broker.requests, [])

    def env_in_reach(self):
        """Tailscale with an env VM online that answers on both ports env reach tries."""
        listeners = [Listener(), Listener()]
        for listener in listeners:
            self.addCleanup(listener.close)
        patcher = mock.patch.object(tools, "ENV_PORTS", tuple(listener.port for listener in listeners))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.box.fake("tailscale")
        self.box.tailscale(peers={"a": self.box.env_peer("env-x")})

    def test_a_machine_whose_env_routes_and_reach_pass_asks_for_docker_and_deploymate_tasks(self):
        self.env_in_reach()
        text, failed = self.take()
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next")[0]["query"], {"capabilities": "docker,deploymate"})
        os.unlink(self.box.root / "docker-up")
        self.broker.next = {**self.broker.next, "issue": 43, "title": "Another thing"}
        self.take()
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next")[1]["query"], {"capabilities": "deploymate"})

    def test_without_env_routes_or_reach_the_next_task_is_asked_without_deploymate(self):
        self.env_in_reach()
        self.broker.refuse[("GET", "/v1/donor/envs")] = (503, "the broker runs no DeployMate envs")
        self.take()
        self.box.tailscale(backend="Stopped")
        self.broker.refuse.clear()
        self.broker.next = {**self.broker.next, "issue": 43, "title": "Another thing"}
        self.take()
        self.assertEqual([entry["query"] for entry in self.broker.seen("GET", "/v1/donor/next")],
                         [{"capabilities": "docker"}, {"capabilities": "docker"}])
        self.assertEqual(len(self.broker.seen("GET", "/v1/donor/envs")), 2)

    def test_named_issues_ask_no_capabilities(self):
        self.env_in_reach()
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next"), [])
        self.assertEqual(self.broker.seen("GET", "/v1/donor/envs"), [])

    def test_no_argument_takes_the_next_task_with_the_machines_capabilities(self):
        text, failed = self.take()
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next")[0]["query"], {"capabilities": "docker"})
        self.assertEqual(self.broker.seen("POST", "/v1/donor/claims/42")[0]["query"], {})
        self.assertEqual(self.broker.seen("GET", "/repos/acme/vinculum/issues/42"), [])
        self.assertTrue(self.worktree(42, "make-the-thing-work").is_dir())

    def test_without_docker_the_next_task_is_asked_with_no_capability(self):
        os.unlink(self.box.root / "docker-up")
        self.take()
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next")[0]["query"], {"capabilities": ""})

    def test_a_feature_takes_its_next_task_and_claims_it_named(self):
        text, failed = self.take(feature=900)
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.seen("GET", "/v1/donor/next")[0]["query"],
                         {"capabilities": "docker", "feature": "900"})
        self.assertEqual(self.broker.seen("POST", "/v1/donor/claims/42")[0]["query"], {"named": "true"})

    def test_a_branch_an_earlier_attempt_pushed_wins(self):
        sha = self.box.github_branch("42-earlier-attempt", {"work.txt": "half done\n"})
        text, failed = self.take()
        self.assertFalse(failed, text)
        worktree = self.worktree(42, "earlier-attempt")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), sha)
        self.assertEqual(self.box.git("symbolic-ref", "--short", "HEAD", cwd=worktree), "42-earlier-attempt")
        self.assertIn("from origin/42-earlier-attempt", text)

    def test_the_slug_is_the_dispatchers(self):
        self.assertEqual(tools.slug("PEP: Ä tidy-up of the Dienste popup, which stays closed"),
                         "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(tools.slug("!!!"), "task")
        self.assertEqual(tools.slug("x" * 50), "x" * 40)

    def test_a_refused_claim_is_the_brokers_message_and_makes_nothing(self):
        self.broker.refuse[("POST", "/v1/donor/claims/7")] = (409, "#7 is blocked by #6")
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertEqual(text, "#7 is blocked by #6 (HTTP 409)")
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(any(self.box.checkout.parent.glob("work-7-*")))

    def test_no_free_task_is_the_brokers_message(self):
        self.broker.next = None
        text, failed = self.take()
        self.assertTrue(failed)
        self.assertIn("no fleet task is free and ready", text)
        self.assertEqual(self.broker.seen("POST"), [])

    def test_a_failure_after_the_claim_releases_it(self):
        blocker = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        blocker.mkdir()
        (blocker / "note").write_text("mine\n")
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("claimed #7, then failed", text)
        self.assertIn("released the claim again", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertNotIn(7, self.broker.claims)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.key_file(7).exists())
        [window] = usage.pending()
        self.assertEqual(window["claimed_at"], self.broker.windows[7][-1])

    def test_the_release_after_a_failure_waits_300_s_for_the_broker(self):
        blocker = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        blocker.mkdir()
        (blocker / "note").write_text("mine\n")
        with mock.patch.object(pepfleet, "request", wraps=pepfleet.request) as request:
            text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("released the claim again", text)
        releases = [call for call in request.call_args_list if call.args[0] == "DELETE"]
        self.assertEqual([call.kwargs.get("timeout") for call in releases], [300])

    def test_a_take_that_fails_after_its_claim_ends_the_window_at_its_release(self):
        (self.box.root / "mise-fails").touch()
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("released the claim again", text)
        [window] = usage.windows()
        claimed_at, ended = window["claimed_at"], window["until"]
        # A renewal the broker answered before the take's release, noted after it, as a hook's on a leftover record.
        renewed = f"#7: renewed, lease until {stamp(time.time() + 4 * 3600)}"
        usage.claimed(7, {"claimed_at": claimed_at, "message": renewed})
        self.assertEqual([window["until"] for window in usage.windows()], [ended])
        self.assertEqual(usage.released(7, claimed_at), ended)

    def test_a_push_url_of_the_checkout_beside_the_brokers_fails_the_take(self):
        self.box.git("config", "remote.origin.pushurl", "git@example.com:acme/vinculum.git", cwd=self.box.checkout)
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("origin has the push URL git@example.com:acme/vinculum.git besides the broker's", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)

    def test_a_claim_without_an_answer_says_it_may_have_landed(self):
        real, timeouts = pepfleet.http, []

        def http(method, url, *args, **kwargs):
            if method == "POST" and "/v1/donor/claims/" in url:
                timeouts.append(args[2])
                raise socket.timeout("timed out")
            return real(method, url, *args, **kwargs)

        with mock.patch.object(pepfleet, "http", http):
            text, failed = self.take()
        self.assertTrue(failed)
        self.assertIn("The claim of #42 may have landed all the same: take it again with issue 42", text)
        self.assertGreater(timeouts[0], 300)

    def test_a_take_answered_503_then_201_claims(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/claims/7")), 2)
        self.assertIn(7, self.broker.claims)
        self.assertEqual(pepfleet.read_claim(7)["branch"], "7-pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertTrue(pepfleet.key_file(7).exists())

    def test_a_take_answered_503_four_times_claims_nothing(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503, 503, 503, 503]
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertEqual(text, "the server answered HTTP 503 this time (HTTP 503). The claim of #7 may have landed all "
                               "the same: take it again with issue 7, or run fleet_release with issue 7")
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/claims/7")), 4)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(any(self.box.checkout.parent.glob("work-7-*")))

    def test_a_take_of_the_next_task_whose_failed_retries_landed_names_the_issue(self):
        # The broker made the claim and answered 502 each time: the caller learns which issue it holds.
        self.broker.fail[("POST", "/v1/donor/claims/42")] = [502, 502, 502, 502]
        self.broker.land = True
        text, failed = self.take()
        self.assertTrue(failed)
        self.assertEqual(text, "the server answered HTTP 502 this time (HTTP 502). The claim of #42 may have landed "
                               "all the same: take it again with issue 42, or run fleet_release with issue 42")
        self.assertIn(42, self.broker.claims)
        self.assertIsNone(pepfleet.read_claim(42))

    def test_a_take_refused_at_once_is_not_said_to_have_landed(self):
        self.broker.refuse[("POST", "/v1/donor/claims/7")] = (409, "#7 is closed: it is done or dropped")
        text, failed = self.take(issue=7)
        self.assertEqual((text, failed), ("#7 is closed: it is done or dropped (HTTP 409)", True))

    def test_a_take_whose_503_landed_claims_on_the_renewal_its_retry_gets(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.windows[7]), 1)
        self.assertIsNotNone(pepfleet.read_claim(7))
        self.assertTrue(pepfleet.key_file(7).with_name("7.pub").read_text().startswith("ssh-ed25519 "))

    def test_a_failure_after_a_retried_take_was_renewed_keeps_the_claim(self):
        # The retry cannot tell the claim its own first attempt made from a session's elsewhere, which a release ends.
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.bases[7] = "feature/gone"
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertEqual(text, "renewed your claim on #7, then failed: origin has no branch feature/gone, the issue's "
                               "base branch. The claim stays, as the broker answered HTTP 503 first and then had it as "
                               "yours: the first attempt may have made it, or a session elsewhere holds it, whose "
                               "claim a fleet_release here ends too; take it again, or run fleet_release with issue 7.")
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def test_a_failure_after_a_retried_take_on_a_broker_without_a_result_keeps_the_claim(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [502]
        self.broker.omit = {"session", "result"}
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("renewed your claim on #7, then failed", text)
        self.assertIn("the broker answered HTTP 502 first", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def test_a_release_after_a_failed_take_answered_502_then_200_releases(self):
        self.broker.bases[7] = "feature/gone"
        self.broker.fail[("DELETE", "/v1/donor/claims/7")] = [502]
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("released the claim again", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 2)
        self.assertNotIn(7, self.broker.claims)

    def test_a_title_github_does_not_give_keeps_the_claim_and_names_the_branch_after_the_issue(self):
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [503, 503, 503, 503]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("GET", "/repos/acme/vinculum/issues/7")), 4)
        worktree = self.worktree(7, "task")
        self.assertEqual(self.lines(text)[:3], [
            "claimed #7",
            "title: not read (GitHub answered HTTP 503 for #7), so the branch is named after the issue number alone",
            f"worktree: {worktree} on 7-task, from origin/main"])
        self.assertEqual(self.box.git("symbolic-ref", "--short", "HEAD", cwd=worktree), "7-task")
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)
        record = pepfleet.read_claim(7)
        self.assertEqual((record["title"], record["url"], record["branch"]), (None, None, "7-task"))
        status, failed = self.fleet.call("fleet_status", {})
        self.assertFalse(failed, status)
        self.assertIn(f"#7 7-task: worktree {worktree}, key {pepfleet.key_file(7)}, taken ", status)

    def test_a_title_github_does_not_give_takes_an_earlier_attempts_branch(self):
        sha = self.box.github_branch("7-earlier-attempt", {"work.txt": "half done\n"})
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [502, 502, 502, 502]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "earlier-attempt")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), sha)
        self.assertEqual(self.lines(text)[1:3], [
            "title: not read (GitHub answered HTTP 502 for #7)",
            f"worktree: {worktree} on 7-earlier-attempt, from origin/7-earlier-attempt"])

    def test_a_title_read_answered_502_then_200_names_the_branch_after_the_title(self):
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [502]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("GET", "/repos/acme/vinculum/issues/7")), 2)
        self.assertTrue(text.startswith(f"claimed #7: {self.broker.titles[7]} (https://example.com/issues/7)\n"), text)
        self.assertEqual(pepfleet.read_claim(7)["branch"], "7-pep-a-tidy-up-of-the-dienste-popup-which")

    def test_a_title_read_github_asks_to_wait_for_is_not_asked_again_and_keeps_the_claim(self):
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [(503, "600")]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("GET", "/repos/acme/vinculum/issues/7")), 1)
        self.assertIn("title: not read (GitHub answered HTTP 503 for #7)", text)
        self.assertEqual(pepfleet.read_claim(7)["branch"], "7-task")

    def test_a_title_read_github_refuses_is_not_asked_again_and_keeps_the_claim(self):
        del self.broker.titles[7]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("GET", "/repos/acme/vinculum/issues/7")), 1)
        self.assertIn("title: not read (GitHub answered HTTP 404 for #7)", text)
        self.assertEqual(pepfleet.read_claim(7)["branch"], "7-task")

    def test_a_title_read_github_cuts_off_after_its_headers_keeps_the_claim(self):
        real = pepfleet.http

        def http(method, url, *args, **kwargs):
            if url.endswith("/repos/acme/vinculum/issues/7"):
                raise IncompleteRead(b"{", 99)  # what urllib raises when GitHub closes the connection mid-body
            return real(method, url, *args, **kwargs)

        with mock.patch.object(pepfleet, "http", http):
            text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertIn("title: not read (GitHub did not answer for #7: IncompleteRead(1 bytes read, 99 more "
                      "expected))", text)
        self.assertEqual(pepfleet.read_claim(7)["branch"], "7-task")
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def unpushed_work(self, worktree: Path) -> str:
        """A commit in the worktree that origin lacks, as a session at work leaves it; its sha."""
        (worktree / "work.txt").write_text("half done\n")
        self.box.git("add", "work.txt", cwd=worktree)
        self.box.git("commit", "-q", "-m", "half done", cwd=worktree)
        return self.box.git("rev-parse", "HEAD", cwd=worktree)

    def assert_kept(self, text: str, worktree: Path, branch: str, sha: str) -> None:
        """The take renewed #7 and kept the worktree on branch at sha: the record and the answer name it, no other
        worktree of #7 was made, and the renew hook renews the claim for a session there."""
        self.assertEqual(len(self.broker.windows[7]), 1)  # the broker renewed the claim
        record = pepfleet.read_claim(7)
        self.assertEqual((record["branch"], record["worktree"]), (branch, str(worktree)))
        self.assertIn(f"\nworktree: {worktree} on {branch}, from the worktree of the renewed claim\n", text)
        self.assertTrue(text.splitlines()[-1].startswith(f"Start Claude Code in {worktree} and say: "), text)
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), sha)
        self.assertEqual(list(self.box.checkout.parent.glob("work-7-*")), [worktree])
        pepfleet.renew_due(7, time.time() - 1)
        result = run_hook({"hook_event_name": "PostToolUse", "session_id": "s", "cwd": str(worktree),
                           "tool_name": "Bash"})
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
        self.assertEqual(len(self.broker.seen("PUT", "/v1/donor/claims/7")), 1)

    def test_a_renewal_that_reads_the_title_keeps_the_worktree_a_take_without_it_made(self):
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [503, 503, 503, 503]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "task")
        sha = self.unpushed_work(worktree)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[0], f"already claimed #7 by this login since {self.broker.windows[7][-1]}, "
                                              f"from a machine not known: {self.title}")
        self.assert_kept(text, worktree, "7-task", sha)

    def test_a_renewal_whose_title_read_fails_keeps_the_worktree_the_title_named(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        sha = self.unpushed_work(worktree)
        earlier = pepfleet.read_claim(7)
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [503, 503, 503, 503]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:3], [
            f"already claimed #7 by this login since {earlier['claimed_at']}, from a machine not known",
            f"claim: a session on this machine took #7 before, at {earlier['taken_at']}, with the worktree {worktree}",
            "title: not read (GitHub answered HTTP 503 for #7)"])
        self.assert_kept(text, worktree, "7-pep-a-tidy-up-of-the-dienste-popup-which", sha)

    def test_a_renewal_whose_worktree_left_its_branch_plans_again_and_finds_it_in_the_way(self):
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        branch = "7-pep-a-tidy-up-of-the-dienste-popup-which"
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.box.git("checkout", "-q", "-b", "elsewhere", cwd=worktree)
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertTrue(text.startswith(f"renewed your claim on #7, then failed: {worktree} exists and is not on "
                                        f"{branch}: move it aside, then take the task again. The claim stays"), text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])

    def test_a_new_claim_of_an_issue_this_machine_took_before_takes_the_branch_another_attempt_pushed(self):
        self.broker.fail[("GET", "/repos/acme/vinculum/issues/7")] = [503, 503, 503, 503]
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.broker.claims.discard(7)  # the lease lapsed, and an attempt elsewhere pushed its branch
        sha = self.box.github_branch("7-earlier-attempt", {"work.txt": "half done\n"})
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.windows[7]), 2)
        worktree = self.worktree(7, "earlier-attempt")
        self.assertEqual(self.box.git("rev-parse", "HEAD", cwd=worktree), sha)
        self.assertIn(f"worktree: {worktree} on 7-earlier-attempt, from origin/7-earlier-attempt", text)
        record = pepfleet.read_claim(7)
        self.assertEqual((record["branch"], record["worktree"]), ("7-earlier-attempt", str(worktree)))

    def taken_elsewhere(self, machine) -> str:
        """#7 as a take on another machine of this login leaves it: the broker's live claim in a window of its own,
        which claim answers say machine opened, and no record on this machine. The window's claimed_at."""
        claimed_at = stamp(time.time() - 600)
        self.broker.claims.add(7)
        self.broker.windows.setdefault(7, []).append(claimed_at)
        self.broker.claimed_from = machine
        return claimed_at

    def elsewhere_line(self, machine: str) -> str:
        return (f"claim: this machine holds no record of it, so a session on {machine} may be at work on #7; a "
                "fleet_release here ends that session's claim too")

    def test_a_new_claim_says_claimed_as_before_and_names_no_earlier_claim(self):
        self.broker.claimed_from = "mac-one"
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(self.lines(text)[:2], [
            f"claimed #7: {self.title}",
            f"worktree: {worktree} on 7-pep-a-tidy-up-of-the-dienste-popup-which, from origin/main"])
        self.assertNotIn("claim: ", text)

    def test_a_renewal_of_another_machines_claim_names_since_when_and_the_machine_and_that_a_release_ends_it(self):
        claimed_at = self.taken_elsewhere("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-two: {self.title}",
            self.elsewhere_line("mac-two")])
        self.assertEqual(self.broker.windows[7], [claimed_at])  # the broker renewed the claim
        worktree = self.worktree(7, "pep-a-tidy-up-of-the-dienste-popup-which")
        self.assertEqual(text.splitlines()[-1], f"Start Claude Code in {worktree} and say: Run task #7 with the "
                                                f"`task` skill. Your claim session id is {session_of(7)}.")

    def test_a_renewal_of_a_claim_taken_on_this_machine_names_the_earlier_take(self):
        self.broker.claimed_from = "mac-one"
        self.assertFalse(self.take(issue=7)[1])
        earlier = {**pepfleet.read_claim(7), "taken_at": stamp(time.time() - 3600)}
        pepfleet.write_claim(earlier)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {earlier['claimed_at']}, from mac-one: {self.title}",
            f"claim: a session on this machine took #7 before, at {earlier['taken_at']}, with the worktree "
            f"{earlier['worktree']}"])
        self.assertTrue(text.splitlines()[-1].startswith(f"Start Claude Code in {earlier['worktree']} and say: "))

    def assert_machine_not_known(self):
        claimed_at = self.taken_elsewhere(None)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from a machine not known: {self.title}",
            self.elsewhere_line("another machine")])

    def test_a_renewal_whose_answer_names_the_machine_null_says_it_is_not_known(self):
        self.assert_machine_not_known()

    def test_a_renewal_whose_answer_lacks_claimed_from_says_the_machine_is_not_known(self):
        self.broker.omit = {"claimed_from"}
        self.assert_machine_not_known()

    def test_a_retried_take_the_broker_renewed_says_it_cannot_tell_whose_claim_it_is(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.claimed_from = "mac-one"
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {self.broker.windows[7][-1]}, from mac-one: {self.title}",
            "claim: the broker answered HTTP 503 first and then had #7 as yours: the first attempt may have made the "
            "claim, or a session on another machine holds it, and this take cannot tell which; a fleet_release here "
            "ends such a session's claim too"])
        self.assertIn("Start Claude Code", text)

    def test_a_record_of_a_lapsed_claim_is_no_take_here_when_another_machine_opened_the_next(self):
        self.broker.claimed_at = stamp(time.time() - 7200)
        self.assertFalse(self.take(issue=7)[1])
        self.broker.claims.discard(7)  # the lease lapsed
        claimed_at = self.taken_elsewhere("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-two: {self.title}",
            self.elsewhere_line("mac-two")])

    def test_a_record_counts_as_a_take_here_when_the_broker_names_no_claimed_at(self):
        self.broker.keeps_windows = False
        self.assertFalse(self.take(issue=7)[1])
        earlier = pepfleet.read_claim(7)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since a time not known, from a machine not known: {self.title}",
            f"claim: a session on this machine took #7 before, at {earlier['taken_at']}, with the worktree "
            f"{earlier['worktree']}"])

    def here_after_elsewhere_line(self, machine: str) -> str:
        record = pepfleet.read_claim(7)
        return (f"claim: a session on this machine took #7 before, at {record['taken_at']}, with the worktree "
                f"{record['worktree']}, but this machine has no note that it opened the claim, so a session on "
                f"{machine} may be at work on #7; a fleet_release here ends that session's claim too")

    def test_a_take_again_of_a_claim_this_machine_renewed_from_another_still_names_the_other_machine(self):
        claimed_at = self.taken_elsewhere("mac-two")
        self.assertFalse(self.take(issue=7)[1])  # warned; the developer said no, and the record stays
        line = self.here_after_elsewhere_line("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-two: {self.title}", line])

    def test_a_record_with_no_note_of_who_opened_the_claim_names_the_other_machine_as_possible(self):
        # A record of an older plugin, which noted nothing of who opened the window: this machine may have renewed
        # another machine's claim then and said only that it claimed it.
        claimed_at = self.taken_elsewhere("mac-two")
        self.assertFalse(self.take(issue=7)[1])
        pepfleet.write_claim({key: value for key, value in pepfleet.read_claim(7).items() if key != "opened"})
        line = self.here_after_elsewhere_line("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-two: {self.title}", line])

    def test_a_take_again_of_a_claim_this_machine_opened_keeps_saying_it_took_it_before(self):
        self.assertFalse(self.take(issue=7)[1])
        self.assertFalse(self.take(issue=7)[1])
        record = pepfleet.read_claim(7)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[1], f"claim: a session on this machine took #7 before, at "
                                              f"{record['taken_at']}, with the worktree {record['worktree']}")

    def test_a_failure_after_a_take_again_of_a_claim_this_machine_renewed_from_another_warns_of_the_release(self):
        self.taken_elsewhere("mac-two")
        self.assertFalse(self.take(issue=7)[1])
        self.broker.bases[7] = "feature/gone"
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("The claim stays, as it was yours before, but this machine has no note that it opened it, so a "
                      "session on mac-two may be at work on it, whose claim a fleet_release here ends too;", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])

    def test_a_failure_after_a_retried_take_renewed_a_claim_this_machine_has_an_older_record_of_cannot_tell(self):
        self.broker.claimed_at = stamp(time.time() - 7200)
        self.assertFalse(self.take(issue=7)[1])
        self.broker.claims.discard(7)  # the lease lapsed
        self.broker.claimed_at = None
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.bases[7] = "feature/gone"
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn("The claim stays, as the broker answered HTTP 503 first and then had it as yours: the first "
                      "attempt may have made it, or a session elsewhere holds it, whose claim a fleet_release here "
                      "ends too;", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def on_the_tailnet_as(self, dns_name: str | None) -> None:
        """This machine on the tailnet, under the MagicDNS name dns_name, or none."""
        self.box.fake("tailscale")
        self.box.tailscale(dns_name=dns_name)

    def tailscale_calls(self) -> list:
        return [call for call in self.box.calls() if call[0] == "tailscale"]

    def assert_claim_stays(self, since: str) -> None:
        """A take that renewed #7 and then failed, whose answer gives since as the reason the claim stays."""
        text, failed = self.take(issue=7)
        self.assertTrue(failed)
        self.assertIn(f"renewed your claim on #7, then failed: origin has no branch feature/gone, the issue's base "
                      f"branch. The claim stays, as {since}; take it again", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)

    def test_a_renewal_without_a_record_of_a_claim_opened_from_this_machine_says_the_claim_is_this_machines(self):
        self.on_the_tailnet_as("Mac-One.example.ts.net.")
        claimed_at = self.taken_elsewhere("mac-one")  # as another session here leaves it, or a lost record
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-one: {self.title}",
            "claim: #7 is this machine's claim, but this machine holds no record of it: another session here took "
            "it, an earlier take here took it and then failed, or its record was lost; another session on this "
            "machine may be at work on #7, and a fleet_release here ends that session's claim too"])
        self.assertIn("Start Claude Code", text)

    def test_a_renewal_with_a_record_noting_no_opening_of_a_claim_from_this_machine_says_it_is_this_machines(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        claimed_at = self.taken_elsewhere("mac-one")
        self.assertFalse(self.take(issue=7)[1])  # a renewal, whose record notes no opening
        record = pepfleet.read_claim(7)
        self.assertNotIn("opened", record)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-one: {self.title}",
            f"claim: a session on this machine took #7 before, at {record['taken_at']}, with the worktree "
            f"{record['worktree']}, and the claim is this machine's, but this machine has no note that it opened the "
            "claim, so another session on this machine may be at work on #7; a fleet_release here ends that "
            "session's claim too"])

    def test_a_retried_take_the_broker_renewed_from_this_machine_says_the_claim_is_this_machines(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.claimed_from = "mac-one"
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {self.broker.windows[7][-1]}, from mac-one: {self.title}",
            "claim: the broker answered HTTP 503 first and then had #7 as this machine's claim: the first attempt "
            "may have made it, or another session on this machine holds it, and this take cannot tell which; a "
            "fleet_release here ends such a session's claim too"])

    def test_renewals_of_another_machines_claim_read_as_before_where_tailscale_names_this_machine(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        claimed_at = self.taken_elsewhere("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[1], self.elsewhere_line("mac-two"))
        line = self.here_after_elsewhere_line("mac-two")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-two: {self.title}", line])

    def test_a_retried_take_renewed_from_another_machine_reads_as_before_where_tailscale_names_this_machine(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.claimed_from = "mac-two"
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[1], (
            "claim: the broker answered HTTP 503 first and then had #7 as yours: the first attempt may have made the "
            "claim, or a session on another machine holds it, and this take cannot tell which; a fleet_release here "
            "ends such a session's claim too"))

    def test_a_renewal_whose_answer_names_no_machine_reads_as_before_and_runs_no_tailscale(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.broker.omit = {"claimed_from"}
        self.assert_machine_not_known()
        self.assertEqual(self.tailscale_calls(), [])

    def test_a_new_claim_and_a_renewal_of_a_claim_this_machine_opened_run_no_tailscale(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.broker.claimed_from = "mac-one"
        self.assertFalse(self.take(issue=7)[1])
        record = pepfleet.read_claim(7)
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[1], f"claim: a session on this machine took #7 before, at "
                                              f"{record['taken_at']}, with the worktree {record['worktree']}")
        self.assertEqual(self.tailscale_calls(), [])

    def test_a_renewal_from_this_machine_reads_as_before_where_tailscale_status_names_no_dns_name(self):
        self.on_the_tailnet_as(None)
        claimed_at = self.taken_elsewhere("mac-one")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-one: {self.title}",
            self.elsewhere_line("mac-one")])
        self.assertEqual(len(self.tailscale_calls()), 1)

    def test_a_renewal_from_this_machine_reads_as_before_where_tailscale_status_fails(self):
        self.box.fake("tailscale")  # with no status to print, it fails as with tailscaled down
        claimed_at = self.taken_elsewhere("mac-one")
        text, failed = self.take(issue=7)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [
            f"already claimed #7 by this login since {claimed_at}, from mac-one: {self.title}",
            self.elsewhere_line("mac-one")])
        self.assertEqual(len(self.tailscale_calls()), 1)
        self.assertIn("Start Claude Code", text)

    def test_a_failure_after_renewing_a_claim_from_this_machine_without_a_record_names_another_session_here(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.taken_elsewhere("mac-one")
        self.broker.bases[7] = "feature/gone"
        self.assert_claim_stays("it was this machine's before, and with no record of it here another session on "
                                "this machine may be at work on it, whose claim a fleet_release here ends too")

    def test_a_failure_after_renewing_a_claim_from_this_machine_whose_record_notes_no_opening_names_another_one(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.taken_elsewhere("mac-one")
        self.assertFalse(self.take(issue=7)[1])
        self.broker.bases[7] = "feature/gone"
        self.assert_claim_stays("it was yours before and is this machine's, but this machine has no note that it "
                                "opened it, so another session on this machine may be at work on it, whose claim a "
                                "fleet_release here ends too")

    def test_a_failure_after_a_retried_take_renewed_a_claim_from_this_machine_names_another_session_here(self):
        self.on_the_tailnet_as("mac-one.example.ts.net.")
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [503]
        self.broker.land = True
        self.broker.claimed_from = "mac-one"
        self.broker.bases[7] = "feature/gone"
        self.assert_claim_stays("the broker answered HTTP 503 first and then had it as this machine's claim: the "
                                "first attempt may have made it, or another session on this machine holds it, whose "
                                "claim a fleet_release here ends too")

    def test_an_issue_and_a_feature_together_are_refused(self):
        text, failed = self.take(issue=7, feature=900)
        self.assertEqual((text, failed), ("name an issue or a feature, not both", True))
        self.assertEqual(self.broker.requests, [])


class ReleaseDuringTakeTest(FleetCase):
    """fleet_take_task on #7 and a release of the claim that comes after the broker answered the take: the window
    ends at the release, and the claim's record stays stopped or gone, whether the release lands on this machine
    before the take's writes or during them."""

    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        self.worktree = self.box.checkout.parent / "work-7-pep-a-tidy-up-of-the-dienste-popup-which"

    def hold(self):
        """Claim 7 as a session works on it: taken before, with its record, window and renew time."""
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        self.claimed_at = self.broker.windows[7][-1]

    def window(self):
        [window] = [window for window in usage.windows() if window["claimed_at"] == self.broker.windows[7][-1]]
        return window

    def take_racing(self, release):
        """fleet_take_task on #7 with release run after the broker's answer, while the take installs the toolchain."""
        real = tools.mise_install

        def mise_install(*args, **kwargs):
            release()
            return real(*args, **kwargs)

        with mock.patch.object(tools, "mise_install", mise_install):
            return self.fleet.call("fleet_take_task", {"issue": 7})

    def claim_py_release(self):
        """The task skill's `claim.py release` in the worktree: the broker releases the claim, then the hook runs
        after the Bash call. self.ended is the end the hook noted."""
        self.broker.claims.discard(7)
        before = int(time.time())
        self.release_hook()
        self.ended = self.window()["until"]
        self.assertTrue(before <= pepfleet.parse_time(self.ended) <= time.time(), self.ended)

    def release_hook(self):
        """The hook after the Bash call whose `claim.py release` released #7."""
        self.hook({"tool_input": {"command": RELEASE},
                   "tool_response": {"stdout": FakeBroker.RELEASED.format(n=7) + "\n", "stderr": "",
                                     "interrupted": False}})

    def fleet_release(self):
        """fleet_release in another session. self.ended is the end it noted."""
        before = int(time.time())
        text, failed = tools.Fleet(server.TokenStore(), platform="darwin").call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.ended = self.window()["until"]
        self.assertTrue(before <= pepfleet.parse_time(self.ended) <= time.time(), self.ended)

    def hook(self, fields=None):
        result = run_hook({"hook_event_name": "PostToolUse", "session_id": "s", "cwd": str(self.worktree),
                           "tool_name": "Bash", **(fields or {})})
        self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)

    def assert_told_released(self, text):
        self.assertEqual(text.splitlines()[-1], f"released: #7 was released at {self.ended}, while its worktree was "
                                                "being made, so this machine does not renew the claim. The worktree "
                                                "stays; to work on the task, take it again with issue 7.")
        self.assertNotIn("Start Claude Code", text)

    def assert_gone(self):
        """No record, renew time or key pair of #7: nothing on this machine renews the claim."""
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.renew_file(7).exists())
        self.assertFalse(pepfleet.key_file(7).exists())
        self.assertFalse(pepfleet.key_file(7).with_name("7.pub").exists())

    def test_a_claim_py_release_after_the_takes_renewal_keeps_its_end_and_its_stopped_record(self):
        self.hold()
        taken = pepfleet.read_claim(7)["taken_at"]
        text, failed = self.take_racing(self.claim_py_release)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[:2], [  # the head of a take that goes on
            f"already claimed #7 by this login since {self.claimed_at}, from a machine not known: "
            f"{self.broker.titles[7]} (https://example.com/issues/7)",
            f"claim: a session on this machine took #7 before, at {taken}, with the worktree {self.worktree}"])
        self.assertEqual(self.broker.windows[7], [self.claimed_at])  # the broker renewed the claim for the take
        self.assertEqual(self.window()["until"], self.ended)
        self.assertEqual(pepfleet.read_claim(7).get("stopped"), f"claim.py release released it at {self.ended}")
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at])
        self.assert_told_released(text)
        pepfleet.renew_due(7, time.time() - 1)
        self.hook()
        self.assertEqual(self.broker.seen("PUT", "/v1/donor/claims/7"), [])

    def test_a_fleet_release_after_the_takes_renewal_keeps_its_end_and_no_record_comes_back(self):
        self.hold()
        self.broker.refuse[("POST", "/v1/donor/claims/7/usage")] = (502, "could not record the report; send it again")
        text, failed = self.take_racing(self.fleet_release)
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.windows[7], [self.claimed_at])
        self.assertEqual(self.window()["until"], self.ended)
        self.assert_gone()
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at])
        self.assert_told_released(text)

    def test_a_fleet_release_of_a_new_claim_before_the_take_writes_leaves_no_record_renew_time_or_key(self):
        text, failed = self.take_racing(self.fleet_release)
        self.assertFalse(failed, text)
        window = self.window()
        self.assertEqual((window["until"], window["worktree"]), (self.ended, str(self.worktree)))
        self.assert_gone()
        self.assertEqual(self.broker.reports[0][1]["claimed_at"], self.broker.windows[7][-1])
        self.assertEqual(usage.pending(), [window])  # the release's report knew no worktree
        self.assert_told_released(text)

    def test_a_take_released_meanwhile_names_a_newer_pep_fleet_ahead_of_its_last_line(self):
        self.runs_plugin("0.9.0")
        self.installed(self.install("0.10.0"))
        text, failed = self.take_racing(self.fleet_release)
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[-2], NEWER_PLUGIN)
        self.assert_told_released(text)

    def test_a_fleet_release_before_the_take_notes_its_reused_worktree_leaves_the_sessions_there_to_report(self):
        branch, _, worktree = tools.plan_worktree(self.box.checkout, 7, self.broker.titles[7], "main")
        self.assertEqual(worktree, self.worktree)
        self.box.git("worktree", "add", "-q", str(worktree), "-b", branch, "origin/main", cwd=self.box.checkout)
        claimed = int(time.time()) - 600
        self.broker.claimed_at = stamp(claimed)
        projects = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"
        Session(projects, claimed, worktree).reply(60, usage=tokens(1, 2, 3, 4, 5)).save()  # at work in the claim
        text, failed = self.take_racing(self.fleet_release)
        self.assertFalse(failed, text)
        self.assertIn("from the worktree an earlier take left", text)
        self.assert_told_released(text)
        self.assertEqual([(n, body["sessions"]) for n, body in self.broker.reports], [(7, 0)])
        [due] = usage.pending()
        self.assertEqual((due["claimed_at"], due["until"], due["worktree"]), (stamp(claimed), self.ended,
                                                                               str(worktree)))
        self.assertEqual(usage.report_ended(), [f"#7 from {stamp(claimed)}: reported 1 session from "
                                                f"{stamp(claimed + 60)} to {stamp(claimed + 60)} on {OPUS}"])
        self.assertEqual([(n, body["sessions"]) for n, body in self.broker.reports], [(7, 0), (7, 1)])
        self.assertEqual(usage.pending(), [])

    def late_hook_mark(self) -> str:
        """Claim 7 held, released by `claim.py release` in a Bash call that goes on, taken again meanwhile, and the
        hook at the call's end marking the new claim's window. Returns the new claim's claimed_at once a take asks a
        whole second after the second the mark names."""
        self.broker.claimed_at = stamp(time.time() - 600)
        self.hold()
        self.broker.claimed_at = None
        self.broker.claims.discard(7)  # claim.py release of the claim, in a Bash call that goes on
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        claimed_at = self.broker.windows[7][-1]
        self.assertNotEqual(claimed_at, self.claimed_at)
        self.release_hook()  # once the Bash call ends: it ends the new claim's window, the one the record names
        marked = usage.released(7, claimed_at)
        self.assertEqual(pepfleet.read_claim(7)["stopped"], f"claim.py release released it at {marked}")
        while time.time() < pepfleet.parse_time(marked) + 1:
            time.sleep(0.05)
        self.broker.lease = stamp(time.time() + 4 * 3600)
        return claimed_at

    def test_a_take_asked_after_a_late_claim_py_release_hook_ended_its_new_claim_renews_that_claim_again(self):
        claimed_at = self.late_hook_mark()
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertIn("Start Claude Code", text)
        self.assertEqual(self.broker.windows[7][-1], claimed_at)  # the broker renewed the new claim
        record = pepfleet.read_claim(7)
        self.assertEqual(record["claimed_at"], claimed_at)
        self.assertNotIn("stopped", record)
        self.assertGreater(pepfleet.renew_file(7).stat().st_mtime, time.time())
        window = self.window()
        self.assertEqual((window["until"], window["released"]), (self.broker.lease, []))
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at])
        pepfleet.renew_due(7, time.time() - 1)
        self.hook()
        self.assertEqual(len(self.broker.seen("PUT", "/v1/donor/claims/7")), 1)

    def test_a_claim_py_release_after_a_take_dropped_a_late_hooks_mark_ends_the_window_at_its_own_time(self):
        claimed_at = self.late_hook_mark()
        noted = []

        def release():
            self.broker.claims.discard(7)
            before = int(time.time())
            self.release_hook()
            noted.append((before, time.time()))

        text, failed = self.take_racing(release)
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.windows[7][-1], claimed_at)  # the broker renewed the claim for the take
        [(before, after)] = noted
        window = self.window()
        self.ended = window["until"]
        self.assertTrue(before <= pepfleet.parse_time(self.ended) <= after, self.ended)
        self.assertEqual(window["released"], [self.ended])
        self.assert_told_released(text)
        self.assertIn("stopped", pepfleet.read_claim(7))
        self.assertEqual([window["claimed_at"] for window in usage.pending()], [self.claimed_at, claimed_at])
        pepfleet.renew_due(7, time.time() - 1)
        self.hook()
        self.assertEqual(self.broker.seen("PUT", "/v1/donor/claims/7"), [])

    def released_while_writing(self, release):
        """fleet_take_task on #7, with release run in another thread once the take found no release on the window
        and before it writes the claim's record. The take writes once release waits for the renew lock or is done."""
        real_write, real_flock = pepfleet.write_claim, fcntl.flock
        held = pepfleet.renew_file(7).stat().st_ino
        settled = threading.Event()

        def run():
            try:
                release()
            finally:
                settled.set()

        releasing = threading.Thread(target=run)

        def flock(fd, operation):
            if threading.current_thread() is not releasing or os.fstat(fd).st_ino != held:
                return real_flock(fd, operation)
            try:
                real_flock(fd, operation | fcntl.LOCK_NB)
            except OSError:
                settled.set()  # the take holds the lock
                real_flock(fd, operation)

        def write_claim(record):
            if threading.current_thread() is not releasing and not releasing.ident:
                releasing.start()
                self.assertTrue(settled.wait(30))
            real_write(record)

        with mock.patch.object(fcntl, "flock", flock), mock.patch.object(pepfleet, "write_claim", write_claim):
            text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        releasing.join(30)
        self.assertFalse(releasing.is_alive())
        return text, failed

    def test_a_claim_py_release_while_the_take_writes_waits_and_stops_the_record_it_wrote(self):
        self.hold()
        ended = time.time()

        def release():
            self.broker.claims.discard(7)
            load_script(HOOK).end(7, ended)

        text, failed = self.released_while_writing(release)
        self.assertFalse(failed, text)
        self.assertIn("Start Claude Code", text)  # the take saw no release, and wrote before it
        self.assertEqual(self.window()["until"], stamp(ended))
        self.assertEqual(pepfleet.read_claim(7).get("stopped"), f"claim.py release released it at {stamp(ended)}")

    def test_a_fleet_release_while_the_take_writes_waits_and_deletes_what_it_wrote(self):
        self.hold()
        text, failed = self.released_while_writing(self.fleet_release)
        self.assertFalse(failed, text)
        self.assertIn("Start Claude Code", text)
        self.assertEqual(self.window()["until"], self.ended)
        self.assert_gone()

    def test_a_take_a_fleet_release_outran_keeps_the_key_pair_a_later_take_made(self):
        self.broker.claimed_at = stamp(time.time() - 600)
        self.hold()
        self.broker.claimed_at = None
        real_lock = pepfleet.renew_lock
        later, made, go, answers = [], threading.Event(), threading.Event(), []

        def renew_lock(n, create=False):
            if threading.current_thread() in later:
                made.set()  # the later take made its key pair and comes to the lock
                self.assertTrue(go.wait(30))
            return real_lock(n, create)

        def take():
            answers.append(tools.Fleet(server.TokenStore(), platform="darwin").call("fleet_take_task", {"issue": 7}))

        def release():
            if later:
                return
            self.fleet_release()
            later.append(threading.Thread(target=take))
            later[0].start()
            self.assertTrue(made.wait(60))

        with mock.patch.object(pepfleet, "renew_lock", renew_lock):
            text, failed = self.take_racing(release)
            go.set()
            later[0].join(60)
        self.assertFalse(failed, text)
        self.assert_told_released(text)
        [(text, failed)] = answers
        self.assertFalse(failed, text)
        self.assertIn("Start Claude Code", text)
        record = pepfleet.read_claim(7)
        self.assertEqual(record["claimed_at"], self.broker.windows[7][-1])
        self.assertNotEqual(record["claimed_at"], self.claimed_at)
        self.assertTrue(Path(record["key"]).exists())
        self.assertTrue(Path(record["key"] + ".pub").exists())


class StatusReleaseTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        self.record = pepfleet.read_claim(7)

    def test_status_names_the_login_broker_and_claims(self):
        text, failed = self.fleet.call("fleet_status", {})
        self.assertFalse(failed)
        lines = self.lines(text)
        self.assertEqual(lines[0], f"you: {LOGIN} as donor-dev, a lender; naming an issue or a feature, a team "
                                   "developer")
        self.broker.whoami.update(kind="operator", named_kind="operator")
        text, _ = self.fleet.call("fleet_status", {})
        self.assertEqual(self.lines(text)[0], f"you: {LOGIN} as donor-dev, an operator; naming an issue or a "
                                              "feature, an operator")
        self.assertEqual(lines[1], f"broker: {self.broker.url}")
        self.assertEqual(lines[2], f"checkout: {self.box.checkout}")
        self.assertTrue(lines[3].startswith(f"#7 {self.record['branch']}: worktree {self.record['worktree']}, key "
                                            f"{self.record['key']}, taken "))

    def test_a_release_whose_window_cannot_be_noted_still_drops_the_claim_key_and_record(self):
        with mock.patch.object(usage, "keep", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                self.fleet.call("fleet_release", {"issue": 7})
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.renew_file(7).exists())
        self.assertFalse(pepfleet.key_file(7).exists())

    def test_release_drops_the_claim_key_and_record_and_keeps_the_worktree(self):
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.key_file(7).exists())
        self.assertFalse(Path(str(pepfleet.key_file(7)) + ".pub").exists())
        self.assertTrue(Path(self.record["worktree"]).is_dir())
        self.assertEqual(self.lines(text)[0], self.broker.RELEASED.format(n=7))
        self.assertIn(f"the worktree {self.record['worktree']} stays", text)
        self.assertIn("claims: none on this machine", self.fleet.call("fleet_status", {})[0])

    def test_release_waits_300_s_for_the_broker(self):
        with mock.patch.object(pepfleet, "request", wraps=pepfleet.request) as request:
            text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        releases = [call for call in request.call_args_list if call.args[0] == "DELETE"]
        self.assertEqual([call.kwargs.get("timeout") for call in releases], [300])

    def test_take_keeps_the_claims_window_and_release_reports_on_it(self):
        claimed_at = self.broker.windows[7][-1]
        self.assertEqual(self.record["claimed_at"], claimed_at)
        [window] = usage.windows()
        self.assertEqual((window["claimed_at"], window["worktree"]), (claimed_at, self.record["worktree"]))
        self.assertAlmostEqual(pepfleet.parse_time(window["until"]), time.time() + 4 * 3600, delta=60)
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertEqual(self.broker.reports, [(7, {"claimed_at": claimed_at, "sessions": 0, "first_message_at": None,
                                                    "last_message_at": None, "models": {}})])
        self.assertIn("usage: reported no session", text)

    def test_release_of_a_claim_the_broker_no_longer_has_cleans_up(self):
        self.broker.claims.discard(7)
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed)
        self.assertIn("the broker holds no claim of yours on #7", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))

    def test_a_release_answered_502_then_200_releases(self):
        self.broker.fail[("DELETE", "/v1/donor/claims/7")] = [502]
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertEqual(self.lines(text)[0], self.broker.RELEASED.format(n=7))
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 2)
        self.assertNotIn(7, self.broker.claims)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.key_file(7).exists())

    def test_a_failed_take_of_a_claim_held_before_keeps_it(self):
        self.box.git("remote", "set-url", "origin", "file:///nonexistent/vinculum.git", cwd=self.box.checkout)
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertTrue(failed)
        self.assertIn("renewed your claim on #7, then failed", text)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertIn(7, self.broker.claims)
        self.assertIsNotNone(pepfleet.read_claim(7))
        self.assertTrue(pepfleet.key_file(7).exists())

    def test_a_release_in_another_session_ends_the_held_claim_token(self):
        self.assertEqual(self.store.get("github", 7)["token"], "tok-7-1")
        text, failed = tools.Fleet(server.TokenStore(), platform="darwin").call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        with self.assertRaisesRegex(pepfleet.FleetError, "no live claim of yours on #7"):
            self.store.get("github", 7)

    def test_release_the_broker_fails_keeps_the_record(self):
        self.broker.refuse[("DELETE", "/v1/donor/claims/7")] = (502, "GitHub did not answer")
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertTrue(failed)
        self.assertIn("The local record stays", text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 4)
        self.assertIsNotNone(pepfleet.read_claim(7))


# A main whose webapps workspace has a package.json and a bun.lock, with node_modules ignored as in the checkout.
WEBAPPS = {"webapps/package.json": '{"name": "webapps"}\n', "webapps/bun.lock": "lock 1\n",
           ".gitignore": "node_modules/\n"}


class NodeModulesTest(FleetCase):
    """fleet_take_task's step after mise install: the worktree's webapps/node_modules."""

    def setUp(self):
        super().setUp()
        self.box.make_github(WEBAPPS)
        self.box.clone()
        self.box.fake("docker", "mise", "cp")
        self.box.docker_up()
        package = self.box.checkout / "webapps" / "node_modules" / "left-pad"
        package.mkdir(parents=True)
        (package / "index.js").write_text("module.exports = 1\n")
        # bun only where mise installs the worktree's pin, so a take that finds it found it through mise.
        self.box.mise_installed("bun", PINS["bun"])
        self.box.fake("bun", directory=self.box.mise_home("bun", PINS["bun"]) / "bin")
        patcher = mock.patch.object(tools, "MACOS_CP", str(self.box.fakes / "cp"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.webapps = self.box.checkout.parent / "work-7-pep-a-tidy-up-of-the-dienste-popup-which" / "webapps"

    def take(self, fleet=None):
        return (fleet or self.fleet).call("fleet_take_task", {"issue": 7})

    def lock_differs(self):
        """#7's base branch, whose bun.lock is not the checkout's."""
        self.broker.bases[7] = "feature/deps"
        self.box.github_branch("feature/deps", {"webapps/bun.lock": "lock 2\n"})

    def node_line(self, text):
        return next(line for line in text.splitlines() if line.startswith("node_modules: "))

    def called(self, name):
        return [call for call in self.box.calls() if call[0] == name]

    def assert_claim_kept(self, text, failed):
        self.assertFalse(failed, text)
        self.assertIsNotNone(pepfleet.read_claim(7))
        self.assertIn(7, self.broker.claims)
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])
        self.assertTrue(self.webapps.parent.is_dir())
        self.assertEqual(text.splitlines()[-1], f"Start Claude Code in {self.webapps.parent} and say: Run task #7 "
                                                f"with the `task` skill. Your claim session id is {session_of(7)}.")

    def test_matching_lock_files_clone_the_checkouts_node_modules_with_cp_c_on_macos(self):
        text, failed = self.take()
        self.assertFalse(failed, text)
        [cp] = self.called("cp")
        source = str(self.box.checkout / "webapps" / "node_modules")
        self.assertEqual(cp[1:4], ["-c", "-R", source])
        self.assertEqual(Path(cp[4]).name, "node_modules")
        copied = self.webapps / "node_modules"
        self.assertFalse(copied.is_symlink())
        self.assertEqual((copied / "left-pad" / "index.js").read_text(), "module.exports = 1\n")
        self.assertEqual(list(self.webapps.glob(".node_modules.*")), [])
        self.assertEqual(self.called("bun"), [])
        self.assertEqual([entry for entry in self.broker.seen("POST", "/v1/donor/token")
                          if entry["query"].get("kind") == "ado"], [])
        self.assertEqual(self.node_line(text), "node_modules: cloned the checkout's webapps/node_modules, as "
                                               "webapps/package.json and webapps/bun.lock match it")
        self.assertIn("toolchain: mise install done in the worktree\nnode_modules: cloned", text)

    def test_matching_lock_files_clone_with_reflink_auto_elsewhere(self):
        text, failed = self.take(tools.Fleet(self.store, platform="linux"))
        self.assertFalse(failed, text)
        [cp] = self.called("cp")
        self.assertEqual(cp[1:4], ["-R", "--reflink=auto", str(self.box.checkout / "webapps" / "node_modules")])
        self.assertTrue((self.webapps / "node_modules" / "left-pad" / "index.js").is_file())
        self.assertEqual(self.called("bun"), [])

    def test_a_differing_lock_file_runs_a_frozen_bun_install_with_the_claims_feed_token_in_buns_env_only(self):
        self.lock_differs()
        text, failed = self.take()
        self.assertFalse(failed, text)
        self.assertEqual(self.called("bun"), [["bun", "install", "--frozen-lockfile", str(self.webapps), None]])
        self.assertEqual(self.called("cp"), [])
        [minted] = [entry for entry in self.broker.seen("POST", "/v1/donor/token")
                    if entry["query"].get("kind") == "ado"]
        self.assertEqual(minted["query"], {"kind": "ado", "issue": "7"})
        token = (self.box.root / "bun-token").read_text()
        self.assertTrue(token.startswith("ado-7-"), token)
        self.assertNotIn("PDX_FEED_TOKEN", os.environ)
        self.assertNotIn(token, text)
        self.assertTrue((self.webapps / "node_modules" / "left-pad").is_dir())
        self.assertEqual(self.node_line(text), "node_modules: bun install --frozen-lockfile done in webapps/")

    def test_a_checkout_without_node_modules_runs_bun_install(self):
        shutil.rmtree(self.box.checkout / "webapps" / "node_modules")
        text, failed = self.take()
        self.assertFalse(failed, text)
        self.assertEqual(len(self.called("bun")), 1)
        self.assertEqual(self.called("cp"), [])

    def test_a_failed_clone_is_one_line_leaves_no_node_modules_and_keeps_the_claim(self):
        (self.box.root / "cp-fails").touch()
        text, failed = self.take()
        self.assert_claim_kept(text, failed)
        [line] = [line for line in text.splitlines() if "node_modules" in line]
        self.assertTrue(line.startswith(f"node_modules: not prepared: {self.box.fakes / 'cp'} -c -R exited 1: cp: "),
                        line)
        self.assertIn("No space left on device. Install it in", line)
        self.assertTrue(line.endswith(f"Install it in {self.webapps} with `PDX_FEED_TOKEN=$(pep-fleet-token ado "
                                      "--issue 7) bun install --frozen-lockfile`"), line)
        self.assertFalse(os.path.lexists(self.webapps / "node_modules"))
        self.assertEqual(list(self.webapps.glob(".node_modules.*")), [])
        self.assertEqual(self.called("bun"), [])

    def test_a_failed_bun_install_is_one_line_without_the_token_and_keeps_the_claim(self):
        self.lock_differs()
        (self.box.root / "bun-fails").touch()
        text, failed = self.take()
        self.assert_claim_kept(text, failed)
        token = (self.box.root / "bun-token").read_text()
        self.assertTrue(token.startswith("ado-7-"), token)
        self.assertNotIn(token, text)
        bun = self.box.mise_home("bun", PINS["bun"]) / "bin" / "bun"
        self.assertTrue(self.node_line(text).startswith(
            f"node_modules: not prepared: {bun} install --frozen-lockfile exited 1: error: GET "
            "https://feed.example.com/@pdx/core - 401 for <token>. Install it in "), text)
        self.assertFalse(os.path.lexists(self.webapps / "node_modules"))

    def test_no_feed_token_is_one_line_and_keeps_the_claim(self):
        self.lock_differs()
        self.broker.ado = False
        text, failed = self.take()
        self.assert_claim_kept(text, failed)
        self.assertTrue(self.node_line(text).startswith(
            "node_modules: not prepared: no Azure DevOps token for the package feed: the broker serves no ado token "
            "yet: kind=github is the one token the broker mints"), text)
        self.assertEqual(self.called("bun"), [])

    def test_without_bun_the_install_is_one_line_and_keeps_the_claim(self):
        self.lock_differs()
        os.unlink(self.box.mise_home("bun", PINS["bun"]) / "bin" / "bun")
        text, failed = self.take()
        self.assert_claim_kept(text, failed)
        self.assertTrue(self.node_line(text).startswith(
            "node_modules: not prepared: bun install --frozen-lockfile exited 127: bun is not installed. "), text)

    def test_a_clone_that_finds_node_modules_made_meanwhile_leaves_them(self):
        real = tools.run

        def run(argv, *args, **kwargs):  # a bun install of the developer's finishes while the copy runs
            result = real(argv, *args, **kwargs)
            if argv[0] == tools.MACOS_CP:
                (self.webapps / "node_modules" / "theirs").mkdir(parents=True)
                (self.webapps / "node_modules" / "theirs" / "index.js").write_text("2\n")
            return result

        with mock.patch.object(tools, "run", run):
            text, failed = self.take()
        self.assert_claim_kept(text, failed)
        self.assertTrue(self.node_line(text).startswith(
            f"node_modules: not prepared: copied, but not moved to {self.webapps / 'node_modules'}: "), text)
        self.assertEqual((self.webapps / "node_modules" / "theirs" / "index.js").read_text(), "2\n")
        self.assertEqual(list(self.webapps.glob(".node_modules.*")), [])

    def test_a_webapps_the_take_cannot_read_fails_no_take(self):
        self.assertFalse(self.take()[1])  # a worktree an earlier claim left, taken again as a new claim
        pepfleet.forget_claim(7)
        self.broker.claims.discard(7)
        self.webapps.chmod(0o600)
        self.addCleanup(self.webapps.chmod, 0o755)
        text, failed = self.take()
        self.assert_claim_kept(text, failed)
        self.assertNotIn("node_modules", text)

    def test_a_multiline_error_is_one_line(self):
        self.lock_differs()
        get = self.store.get

        def token(kind, issue=None):
            if kind == "ado":
                raise pepfleet.FleetError("<html>\n<title>502 Bad Gateway</title>\n</html>")
            return get(kind, issue)

        with mock.patch.object(self.store, "get", token):
            text, failed = self.take()
        self.assert_claim_kept(text, failed)
        self.assertTrue(self.node_line(text).startswith(
            "node_modules: not prepared: no Azure DevOps token for the package feed: <html> <title>502 Bad "
            f"Gateway</title> </html>. Install it in {self.webapps} with "), text)

    def test_a_renewed_claim_keeps_the_node_modules_of_its_worktree(self):
        self.assertFalse(self.take()[1])
        text, failed = self.take()
        self.assertFalse(failed, text)
        self.assertEqual(len(self.called("cp")), 1)
        self.assertEqual(self.node_line(text), "node_modules: the worktree has webapps/node_modules already, which "
                                               "stays as it is")


class RemoveWorktreeTest(FleetCase):
    """fleet_release with remove_worktree."""

    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("docker", "mise")
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        self.record = pepfleet.read_claim(7)
        self.worktree = Path(self.record["worktree"])
        self.branch = self.record["branch"]

    def release(self, **arguments):
        return self.fleet.call("fleet_release", {"issue": 7, **arguments})

    def has_branch(self):
        return tools.git(self.box.checkout, "rev-parse", "--verify", "-q", f"refs/heads/{self.branch}",
                         check=False).returncode == 0

    def commit(self, name):
        (self.worktree / name).write_text(f"{name}\n")
        self.box.git("add", name, cwd=self.worktree)
        self.box.git("commit", "-q", "-m", name, cwd=self.worktree)
        return self.box.git("rev-parse", "HEAD", cwd=self.worktree)

    def to_github(self, ref):
        """The worktree's branch on GitHub as ref, as a push would put it there."""
        self.box.git("-C", str(self.box.github), "fetch", "-q", str(self.worktree), f"{self.branch}:{ref}")

    def assert_released(self, text, failed):
        self.assertFalse(failed, text)
        self.assertEqual(len(self.broker.seen("DELETE", "/v1/donor/claims/7")), 1)
        self.assertIsNone(pepfleet.read_claim(7))
        self.assertFalse(pepfleet.key_file(7).exists())

    def assert_removed(self, text, failed):
        self.assert_released(text, failed)
        self.assertEqual(text.splitlines()[-1], f"removed the worktree {self.worktree} and its branch {self.branch}")
        self.assertFalse(self.worktree.exists())
        self.assertFalse(self.has_branch())
        self.assertNotIn(str(self.worktree), self.box.git("worktree", "list", "--porcelain", cwd=self.box.checkout))

    def assert_stays(self, text, failed, why):
        self.assert_released(text, failed)
        self.assertEqual(text.splitlines()[-1], f"the worktree {self.worktree} stays, as {why}")
        self.assertTrue(self.worktree.is_dir())
        self.assertTrue(self.has_branch())

    def test_remove_worktree_false_keeps_the_worktree_and_says_how_to_remove_it(self):
        text, failed = self.release(remove_worktree=False)
        self.assert_released(text, failed)
        self.assertEqual(text.splitlines()[-1], f"the worktree {self.worktree} stays: remove it with `git worktree "
                                                "remove` once you no longer need it")
        self.assertTrue(self.worktree.is_dir())
        self.assertTrue(self.has_branch())

    def test_a_clean_worktree_on_origins_commits_goes_with_its_branch(self):
        self.assert_removed(*self.release(remove_worktree=True))

    def test_an_ignored_node_modules_keeps_no_worktree(self):
        (self.box.checkout / ".git" / "info" / "exclude").write_text("node_modules/\n")
        (self.worktree / "webapps" / "node_modules" / "left-pad").mkdir(parents=True)
        (self.worktree / "webapps" / "node_modules" / "left-pad" / "index.js").write_text("1\n")
        self.assert_removed(*self.release(remove_worktree=True))

    def test_a_worktree_with_a_changed_and_an_untracked_file_stays_and_says_how_many(self):
        (self.worktree / "README.md").write_text("changed\n")
        (self.worktree / "notes.txt").write_text("mine\n")
        self.assert_stays(*self.release(remove_worktree=True), "git status lists 2 changed or untracked paths in it")
        self.assertEqual((self.worktree / "notes.txt").read_text(), "mine\n")

    def test_a_worktree_with_commits_on_no_branch_of_origin_stays_and_says_how_many(self):
        self.commit("one.txt")
        self.commit("two.txt")
        self.assert_stays(*self.release(remove_worktree=True), "2 commits of its HEAD are on no branch of origin")

    def test_a_branch_pushed_since_the_last_fetch_counts_as_pushed(self):
        self.commit("one.txt")
        self.to_github(f"refs/heads/{self.branch}")
        self.assert_removed(*self.release(remove_worktree=True))

    def test_a_branch_merged_into_the_base_and_deleted_on_origin_counts_as_pushed(self):
        sha = self.commit("one.txt")
        self.to_github(f"refs/heads/{self.branch}")
        self.box.git("fetch", "-q", "origin", cwd=self.box.checkout)
        self.box.git("-C", str(self.box.github), "update-ref", "refs/heads/main", sha)
        self.box.git("-C", str(self.box.github), "update-ref", "-d", f"refs/heads/{self.branch}")
        self.assert_removed(*self.release(remove_worktree=True))
        self.assertEqual(tools.git(self.box.checkout, "rev-parse", "--verify", "-q",
                                   f"refs/remotes/origin/{self.branch}", check=False).returncode, 1)

    def test_a_commit_made_after_the_check_keeps_the_branch_and_the_commit(self):
        real = tools.git

        def git(directory, *args, **kwargs):  # a session in the worktree commits as the removal starts
            if args[:2] == ("worktree", "remove"):
                self.late = self.commit("late.txt")
            return real(directory, *args, **kwargs)

        with mock.patch.object(tools, "git", git):
            text, failed = self.release(remove_worktree=True)
        self.assert_released(text, failed)
        self.assertTrue(text.splitlines()[-1].startswith(
            f"removed the worktree {self.worktree}; its branch {self.branch} stays, as git update-ref -d failed: "),
            text)
        self.assertEqual(self.box.git("rev-parse", f"refs/heads/{self.branch}", cwd=self.box.checkout), self.late)

    def test_a_worktree_a_new_claim_took_during_the_release_stays(self):
        real = tools.git

        def git(directory, *args, **kwargs):  # a take in another session reuses the worktree meanwhile
            result = real(directory, *args, **kwargs)
            if args[:1] == ("fetch",):
                pepfleet.write_claim({**self.record, "session": "the new claim's"})
            return result

        with mock.patch.object(tools, "git", git):
            text, failed = self.release(remove_worktree=True)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[-1], f"the worktree {self.worktree} stays, as a new claim on #7 holds it")
        self.assertTrue(self.worktree.is_dir())
        self.assertTrue(self.has_branch())

    def test_a_worktree_on_another_branch_stays_with_both_branches(self):
        self.box.git("switch", "-q", "-c", "maintenance", "origin/main", cwd=self.worktree)
        self.assert_stays(*self.release(remove_worktree=True),
                          f"it is on maintenance, not on the claim's branch {self.branch}")
        self.assertEqual(self.box.git("branch", "--list", "maintenance", cwd=self.box.checkout).strip("* +"),
                         "maintenance")

    def test_a_worktree_with_a_detached_head_stays(self):
        self.box.git("switch", "-q", "--detach", cwd=self.worktree)
        self.assert_stays(*self.release(remove_worktree=True),
                          f"its HEAD is detached, not on the claim's branch {self.branch}")

    def test_a_removal_git_refuses_keeps_the_worktree_and_the_release(self):
        self.box.git("worktree", "lock", "--reason", "in use", str(self.worktree), cwd=self.box.checkout)
        text, failed = self.release(remove_worktree=True)
        self.assert_released(text, failed)
        self.assertTrue(text.splitlines()[-1].startswith(
            f"the worktree {self.worktree} stays, as git worktree remove failed: fatal: cannot remove a locked "
            "working tree"), text)
        self.assertTrue(self.worktree.is_dir())
        self.assertTrue(self.has_branch())

    def test_a_fetch_that_fails_keeps_the_worktree(self):
        self.box.git("remote", "set-url", "origin", "file:///nonexistent/vinculum.git", cwd=self.box.checkout)
        text, failed = self.release(remove_worktree=True)
        self.assert_released(text, failed)
        self.assertTrue(text.splitlines()[-1].startswith(
            f"the worktree {self.worktree} stays, as without a fetch it is not known whether its commits are on "
            "origin: fatal: '/nonexistent/vinculum.git' does not appear to be a git repository"), text)
        self.assertTrue(self.worktree.is_dir())

    def test_a_worktree_that_is_gone_is_named(self):
        shutil.rmtree(self.worktree)
        text, failed = self.release(remove_worktree=True)
        self.assert_released(text, failed)
        self.assertEqual(text.splitlines()[-1], f"no worktree removed: {self.worktree} is gone")

    def test_a_claim_the_broker_no_longer_holds_still_has_its_worktree_removed(self):
        self.broker.claims.discard(7)
        text, failed = self.release(remove_worktree=True)
        self.assertFalse(failed, text)
        self.assertIn("the broker holds no claim of yours on #7", text)
        self.assertEqual(text.splitlines()[-1], f"removed the worktree {self.worktree} and its branch {self.branch}")
        self.assertFalse(self.worktree.exists())

    def test_a_release_without_a_record_names_no_worktree_to_remove(self):
        pepfleet.forget_claim(7)
        text, failed = self.release(remove_worktree=True)
        self.assertFalse(failed, text)
        self.assertEqual(text.splitlines()[-1],
                         "no worktree removed: this machine has no record of the claim's worktree")
        self.assertTrue(self.worktree.is_dir())

    def test_remove_worktree_is_true_or_false(self):
        text, failed = self.release(remove_worktree="yes")
        self.assertTrue(failed)
        self.assertEqual(text, "remove_worktree is true or false")
        self.assertEqual(self.broker.seen("DELETE", "/v1/donor/claims/7"), [])


class WaitTest(FleetCase):
    """fleet_wait on the claim records of this machine."""

    def hold(self, *issues, **fields):
        for issue in issues:
            pepfleet.write_claim({"issue": issue, "branch": f"{issue}-task",
                                  "worktree": str(self.box.root / f"work-{issue}-task"), **fields})

    def later(self, action, seconds=0.3):
        timer = threading.Timer(seconds, action)
        timer.start()
        self.addCleanup(timer.join)

    def wait(self, **arguments):
        started = time.monotonic()
        text, failed = self.fleet.call("fleet_wait", arguments)
        self.assertFalse(failed, text)
        return text.splitlines(), time.monotonic() - started

    def test_a_claim_py_release_the_hook_notes_ends_the_wait_with_its_stopped_text(self):
        self.hold(7)
        at = stamp(time.time() - 60)
        event = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "cwd": str(self.box.root),
                 "tool_input": {"command": RELEASE},
                 "tool_response": {"stdout": f"#7: the lend broker released the claim at {at}\n"
                                             f"{FakeBroker.RELEASED.format(n=7)}\n"}}
        self.later(lambda: run_hook(event))
        lines, took = self.wait(issues=[7], timeout=30)
        self.assertEqual(lines, [f"#7 stopped: claim.py release released it at {at}"])
        self.assertLess(took, 20)

    def test_a_deleted_record_ends_the_wait(self):
        self.hold(7)
        self.later(lambda: pepfleet.forget_claim(7))
        lines, took = self.wait(issues=[7], timeout=30)
        self.assertEqual(lines, ["#7 stopped: its record is gone"])
        self.assertLess(took, 20)

    def test_one_of_several_claims_stopping_ends_the_wait_and_names_the_ones_still_held(self):
        self.hold(7, 9, 11)
        self.later(lambda: pepfleet.write_claim({**pepfleet.read_claim(9), "stopped": "#9 is not your claim"}))
        lines, _ = self.wait(issues=[7, 9, 11], timeout=30)
        self.assertEqual(lines, ["#9 stopped: #9 is not your claim", "still held: #7, #11"])

    def test_the_wait_ends_at_its_timeout_when_no_claim_stops(self):
        self.hold(7, 9)
        lines, took = self.wait(issues=[7, 9, 7], timeout=1)
        self.assertEqual(lines, ["none of #7, #9 stopped within 1 s"])
        self.assertGreaterEqual(took, 1)
        self.assertLess(took, 5)
        lines, _ = self.wait(issues=[9], timeout=1)
        self.assertEqual(lines, ["#9 did not stop within 1 s"])

    def test_without_a_timeout_the_wait_lasts_the_default(self):
        self.hold(7)
        with mock.patch.object(tools, "WAIT_SECONDS", 1):
            lines, took = self.wait(issues=[7])
        self.assertEqual(lines, ["#7 did not stop within 1 s"])
        self.assertLess(took, 5)

    def test_a_timeout_above_the_cap_is_cut_to_the_cap_and_the_answer_says_so(self):
        self.hold(7)
        with mock.patch.object(tools, "WAIT_CAP", 1):
            lines, took = self.wait(issues=[7], timeout=5)
        self.assertEqual(lines, ["timeout: 5 s is above the cap of 1 s, so the wait lasted 1 s at most",
                                 "#7 did not stop within 1 s"])
        self.assertLess(took, 4)

    def test_the_default_wait_is_300_s_and_its_cap_600_s(self):
        self.assertEqual((tools.WAIT_SECONDS, tools.WAIT_CAP), (300, 600))
        [schema] = [tool["inputSchema"] for tool in tools.TOOLS if tool["name"] == "fleet_wait"]
        self.assertIn("300 by default, 600 at most", schema["properties"]["timeout"]["description"])

    def test_a_claim_stopped_before_the_call_answers_at_once(self):
        self.hold(7, stopped="released at 2026-12-16T09:00:00Z")
        lines, took = self.wait(issues=[7], timeout=30)
        self.assertEqual(lines, ["#7 stopped: released at 2026-12-16T09:00:00Z"])
        self.assertLess(took, 5)

    def test_an_issue_this_machine_holds_no_claim_on_answers_at_once(self):
        self.hold(7)
        lines, took = self.wait(issues=[7, 8], timeout=30)
        self.assertEqual(lines, ["#8: this machine holds no claim on it", "still held: #7"])
        self.assertLess(took, 5)

    def test_the_arguments_are_checked(self):
        issues = "issues is a list of issue numbers, as [7, 9]"
        timeout = "timeout is a whole number of seconds, 1 or more"
        for arguments, error in (({}, issues), ({"issues": []}, issues), ({"issues": 7}, issues),
                                 ({"issues": ["7"]}, issues), ({"issues": [True]}, issues), ({"issues": [0]}, issues),
                                 ({"issues": [7], "timeout": 0}, timeout), ({"issues": [7], "timeout": "5"}, timeout),
                                 ({"issues": [7], "timeout": True}, timeout),
                                 ({"issues": [7], "timeout": 1.5}, timeout)):
            self.assertEqual(self.fleet.call("fleet_wait", arguments), (error, True), arguments)


if __name__ == "__main__":
    unittest.main()
