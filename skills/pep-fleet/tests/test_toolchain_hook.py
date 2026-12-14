"""hooks/toolchain-env.py: a session in the checkout or a claim's worktree gets the toolchain mise resolves there, and
one in a claim's worktree the variables of the deploymate CLI's broker mode."""

import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import unittest
from unittest import mock

from tests.support import PINS, TOOLCHAIN_HOOK, FleetCase, load_script, pepfleet, session_of

SHELLS = [shell for shell in ("bash", "zsh") if shutil.which(shell)]
# In the order the hook writes them.
BROKER_MODE = ("DEPLOYMATE_ISSUE", "DEPLOYMATE_SSH_KEY", "DEPLOYMATE_SESSION", "DEPLOYMATE_BROKER_URL")


class ToolchainHookTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("mise")
        for tool, version in PINS.items():
            self.box.mise_installed(tool, version)
        self.worktree = self.box.root / "repos" / "work-7-tidy-up"
        (self.worktree / "apis").mkdir(parents=True)
        # The task's branch moved node on.
        pins = {**PINS, "node": "26.9.0"}
        (self.worktree / ".tool-versions").write_text("".join(f"{tool} {version}\n" for tool, version in pins.items()))
        self.box.mise_installed("node", "26.9.0")
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree),
                              "session": session_of(7)})
        self.env_file = self.box.root / "claude-env"
        patcher = mock.patch.dict(os.environ, {"CLAUDE_ENV_FILE": str(self.env_file)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.hook = load_script(TOOLCHAIN_HOOK)

    def start(self, cwd):
        self.hook.main(io.StringIO(json.dumps({"hook_event_name": "SessionStart", "session_id": "s",
                                               "source": "startup", "cwd": str(cwd)})))

    def sourced(self, shell, *names):
        """The variables set after the env file is sourced, in a shell that starts with PATH=/usr/bin:/bin."""
        script = '. "$1"; shift; for name in "$@"; do printenv "$name" || :; done'
        argv = [shell, "-f", "-c", script, "sh"] if shell == "zsh" else [shell, "-c", script, "sh"]
        result = subprocess.run([*argv, str(self.env_file), *names], env={"PATH": "/usr/bin:/bin", "HOME": "/nowhere"},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def exported(self):
        """The left side of each line of the env file, `export <name>`, in its order."""
        return [line.split("=", 1)[0] for line in self.env_file.read_text().splitlines()]

    def mise_calls(self):
        return [call[1:-1] for call in self.box.calls() if call[0] == "mise"]

    def test_a_session_in_a_claims_worktree_gets_its_toolchain_in_front_of_the_shells_path(self):
        self.start(self.worktree / "apis")
        self.assertEqual(self.mise_calls(), [["env", "--json", str(self.worktree)],
                                             ["bin-paths", str(self.worktree)]])
        bins = [str(self.box.mise_home(tool, version) / "bin")
                for tool, version in sorted({**PINS, "node": "26.9.0"}.items())]
        for shell in SHELLS:
            with self.subTest(shell=shell):
                path, java_home = self.sourced(shell, "PATH", "JAVA_HOME")
                self.assertEqual(path, ":".join([*bins, "/usr/bin", "/bin"]))
                self.assertEqual(java_home, str(self.box.mise_home("java", PINS["java"])))

    def test_a_session_in_the_checkout_gets_the_checkouts_toolchain(self):
        self.start(self.box.checkout)
        node = str(self.box.mise_home("node", PINS["node"]) / "bin")
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertIn(node, self.sourced(shell, "PATH")[0].split(":"))

    def test_values_are_quoted_for_the_shell_and_odd_names_left_out(self):
        note = "it's \"$HOME\" `false` $(false)"
        (self.box.root / "mise-env.json").write_text(json.dumps({"FLEET_NOTE": note, "NOT-A-NAME": "x"}))
        self.start(self.worktree)
        self.assertNotIn("NOT-A-NAME", self.env_file.read_text())
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(self.sourced(shell, "FLEET_NOTE"), [note])

    def test_a_session_elsewhere_writes_nothing_and_asks_mise_nothing(self):
        other = self.box.root / "repos" / "work-7-tidy-up-other"
        other.mkdir()
        self.start(other)
        self.start(self.box.root / "repos")
        self.assertFalse(self.env_file.exists())
        self.assertEqual(self.mise_calls(), [])

    def test_the_env_file_it_creates_only_its_owner_reads(self):
        self.start(self.worktree)
        self.assertEqual(stat.S_IMODE(self.env_file.stat().st_mode), 0o600)

    def test_a_second_start_adds_no_line_twice_and_keeps_the_lines_before(self):
        self.env_file.write_text("export OTHER=1")
        self.start(self.worktree)
        first = self.env_file.read_text()
        self.start(self.worktree / "apis")
        self.assertEqual(self.env_file.read_text(), first)
        self.assertEqual(first.splitlines()[0], "export OTHER=1")
        self.assertEqual(len(first.splitlines()), 1 + len(BROKER_MODE) + 2)

    def test_without_an_env_file_nothing_happens(self):
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_ENV_FILE"]
            self.start(self.worktree)
        self.assertEqual(self.mise_calls(), [])

    def test_without_mise_a_claims_worktree_gets_only_the_broker_mode_variables(self):
        os.unlink(self.box.fakes / "mise")
        with self.assertRaisesRegex(pepfleet.FleetError, "^mise is not installed: run fleet_setup$"):
            self.start(self.worktree)
        self.assertEqual(self.exported(), [f"export {name}" for name in BROKER_MODE])
        os.unlink(self.env_file)
        with self.assertRaisesRegex(pepfleet.FleetError, "^mise is not installed: run fleet_setup$"):
            self.start(self.box.checkout)
        self.assertFalse(self.env_file.exists())

    def test_a_session_in_a_claims_worktree_gets_the_broker_mode_variables(self):
        self.start(self.worktree / "apis")
        key = self.box.state / "pep-fleet" / "keys" / "7"
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(self.sourced(shell, *BROKER_MODE), ["7", str(key), session_of(7), self.broker.url])
        self.assertEqual(str(pepfleet.key_file(7)), str(key))

    def test_a_claims_worktree_git_worktree_move_took_elsewhere_gets_the_broker_mode_variables(self):
        moved = self.box.root / "moved-7"
        self.box.git("worktree", "add", "-q", "-b", "7-tidy-up", str(moved), cwd=self.box.checkout)
        self.box.git("config", "extensions.worktreeConfig", "true", cwd=self.box.checkout)
        self.box.git("config", "--worktree", "remote.origin.pushurl", "pepfleet::7", cwd=moved)
        self.start(moved)
        written = self.env_file.read_text().splitlines()
        self.assertEqual(self.exported(), [f"export {name}" for name in BROKER_MODE])
        self.assertIn("export DEPLOYMATE_ISSUE=7", written)

    def test_the_checkout_and_other_directories_get_no_broker_mode_variable(self):
        self.start(self.box.checkout / "_fleet")
        self.assertTrue(self.env_file.exists())
        self.assertNotIn("DEPLOYMATE_", self.env_file.read_text())
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(self.sourced(shell, *BROKER_MODE), [])
        os.unlink(self.env_file)
        self.start(self.box.root / "repos")
        self.assertFalse(self.env_file.exists())

    def test_a_claims_worktree_gets_the_recorded_reference_checkouts_and_the_checkout_and_elsewhere_none(self):
        p2 = self.box.root / "my repos" / "p2"
        self.box.git("init", "-q", str(p2))
        clone = self.box.root / "own" / "pp-services"
        self.box.git("init", "-q", str(clone))
        self.box.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=clone)
        linked = self.box.root / "own" / "pp-services-review"  # a linked worktree, whose .git is a file
        self.box.git("worktree", "add", "-q", str(linked), cwd=clone)
        pepfleet.save_config(references={"p2": str(p2), "pp-services": str(linked)})
        self.start(self.worktree / "apis")
        for shell in SHELLS:
            with self.subTest(shell=shell):
                self.assertEqual(self.sourced(shell, "REFERENCE_REPO_P2", "REFERENCE_REPO_PP_SERVICES"),
                                 [str(p2), str(linked)])
        os.unlink(self.env_file)
        self.start(self.box.checkout)
        self.assertTrue(self.env_file.exists())
        self.assertNotIn("REFERENCE_REPO_", self.env_file.read_text())
        os.unlink(self.env_file)
        self.start(self.box.root / "own")
        self.assertFalse(self.env_file.exists())

    def test_a_recorded_checkout_that_is_gone_is_left_out_and_said_and_the_others_are_written(self):
        p2 = self.box.root / "own" / "p2"
        self.box.git("init", "-q", str(p2))
        gone = self.box.root / "own" / "ansible"
        pepfleet.save_config(references={"p2": str(p2), "ansible": str(gone)})
        why = (f"{gone}, the ansible checkout fleet_setup recorded, is no git checkout, so REFERENCE_REPO_ANSIBLE is "
               'not set: give fleet_setup its path in references again, or "" to forget it')
        with self.assertRaisesRegex(pepfleet.FleetError, f"^{re.escape(why)}$"):
            self.start(self.worktree)
        written = self.env_file.read_text()
        self.assertIn(f"export REFERENCE_REPO_P2={p2}", written.splitlines())
        self.assertNotIn("REFERENCE_REPO_ANSIBLE", written)
        self.assertIn("export DEPLOYMATE_ISSUE=7", written.splitlines())
        self.assertIn("export JAVA_HOME=", written)

    def test_a_recorded_linked_worktree_whose_repository_moved_is_left_out(self):
        clone = self.box.root / "own" / "p2-main"
        self.box.git("init", "-q", str(clone))
        self.box.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=clone)
        linked = self.box.root / "own" / "p2"
        self.box.git("worktree", "add", "-q", str(linked), cwd=clone)
        clone.rename(self.box.root / "own" / "p2-moved")  # its .git file names metadata no longer there
        pepfleet.save_config(references={"p2": str(linked)})
        with self.assertRaisesRegex(pepfleet.FleetError, f"^{re.escape(str(linked))}, the p2 checkout"):
            self.start(self.worktree)
        self.assertNotIn("REFERENCE_REPO_P2", self.env_file.read_text())

    def test_the_broker_url_is_the_one_a_search_found_before(self):
        with mock.patch.dict(os.environ):
            del os.environ["PEP_FLEET_BROKER"]
            (pepfleet.state_dir() / "broker").write_text("http://100.64.0.9:8431\n")
            self.start(self.worktree)
        self.assertIn("export DEPLOYMATE_BROKER_URL=http://100.64.0.9:8431", self.env_file.read_text().splitlines())

    def test_no_broker_is_one_line_on_stderr_and_the_other_variables_and_the_toolchain_are_written(self):
        self.box.fake("tailscale")
        self.box.tailscale()  # no tag:fleet peer online
        env = {name: value for name, value in os.environ.items() if name != "PEP_FLEET_BROKER"}
        result = subprocess.run([sys.executable, str(TOOLCHAIN_HOOK)], capture_output=True, text=True, env=env,
                                input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(self.worktree)}),
                                timeout=60)
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        self.assertTrue(result.stderr.startswith("pep-fleet toolchain: no broker, so DEPLOYMATE_BROKER_URL is not set: "
                                                 "no peer tagged tag:fleet is online"), result.stderr)
        written = self.env_file.read_text()
        self.assertNotIn("DEPLOYMATE_BROKER_URL", written)
        for name in BROKER_MODE[:-1] + ("JAVA_HOME", "PATH"):
            self.assertIn(f"export {name}=", written)

    def test_a_claim_without_a_session_gets_the_other_variables_and_says_so(self):
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree)})
        with self.assertRaisesRegex(pepfleet.FleetError, "^the claim on #7 names no session, so DEPLOYMATE_SESSION "
                                                         "is not set$"):
            self.start(self.worktree)
        written = self.env_file.read_text()
        self.assertNotIn("DEPLOYMATE_SESSION", written)
        self.assertIn("export DEPLOYMATE_ISSUE=7", written.splitlines())
        self.assertIn("export JAVA_HOME=", written)

    def test_a_failing_mise_is_one_line_on_stderr_and_never_blocks(self):
        (self.box.root / "mise-fails").touch()
        for event in ({"hook_event_name": "SessionStart", "cwd": str(self.worktree)}, "not json"):
            result = subprocess.run([sys.executable, str(TOOLCHAIN_HOOK)], capture_output=True, text=True,
                                    input=event if isinstance(event, str) else json.dumps(event), timeout=60)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        self.assertEqual(self.exported(), [f"export {name}" for name in BROKER_MODE])


if __name__ == "__main__":
    unittest.main()
