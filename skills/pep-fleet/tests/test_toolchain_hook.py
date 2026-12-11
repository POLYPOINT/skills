"""hooks/toolchain-env.py: a session in the checkout or a claim's worktree gets the toolchain mise resolves there."""

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from tests.support import PINS, TOOLCHAIN_HOOK, FleetCase, pepfleet

SHELLS = [shell for shell in ("bash", "zsh") if shutil.which(shell)]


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
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree)})
        self.env_file = self.box.root / "claude-env"
        patcher = mock.patch.dict(os.environ, {"CLAUDE_ENV_FILE": str(self.env_file)})
        patcher.start()
        self.addCleanup(patcher.stop)
        spec = importlib.util.spec_from_file_location("toolchain_env", TOOLCHAIN_HOOK)
        self.hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.hook)

    def start(self, cwd):
        self.hook.main(io.StringIO(json.dumps({"hook_event_name": "SessionStart", "session_id": "s",
                                               "source": "startup", "cwd": str(cwd)})))

    def sourced(self, shell, *names):
        """The variables after the env file is sourced, in a shell that starts with PATH=/usr/bin:/bin."""
        script = '. "$1"; shift; for name in "$@"; do printenv "$name"; done'
        argv = [shell, "-f", "-c", script, "sh"] if shell == "zsh" else [shell, "-c", script, "sh"]
        result = subprocess.run([*argv, str(self.env_file), *names], env={"PATH": "/usr/bin:/bin", "HOME": "/nowhere"},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.splitlines()

    def install(self, tool, version):
        return self.box.root / "mise-installs" / tool / version

    def mise_calls(self):
        return [call[1:-1] for call in self.box.calls() if call[0] == "mise"]

    def test_a_session_in_a_claims_worktree_gets_its_toolchain_in_front_of_the_shells_path(self):
        self.start(self.worktree / "apis")
        self.assertEqual(self.mise_calls(), [["env", "--json", str(self.worktree)],
                                             ["bin-paths", str(self.worktree)]])
        bins = [str(self.install(tool, version) / "bin")
                for tool, version in sorted({**PINS, "node": "26.9.0"}.items())]
        for shell in SHELLS:
            with self.subTest(shell=shell):
                path, java_home = self.sourced(shell, "PATH", "JAVA_HOME")
                self.assertEqual(path, ":".join([*bins, "/usr/bin", "/bin"]))
                self.assertEqual(java_home, str(self.install("java", PINS["java"])))

    def test_a_session_in_the_checkout_gets_the_checkouts_toolchain(self):
        self.start(self.box.checkout)
        node = str(self.install("node", PINS["node"]) / "bin")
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

    def test_a_second_start_adds_no_line_twice_and_keeps_the_lines_before(self):
        self.env_file.write_text("export OTHER=1")
        self.start(self.worktree)
        first = self.env_file.read_text()
        self.start(self.worktree / "apis")
        self.assertEqual(self.env_file.read_text(), first)
        self.assertEqual(first.splitlines()[0], "export OTHER=1")
        self.assertEqual(len(first.splitlines()), 3)

    def test_without_an_env_file_nothing_happens(self):
        with mock.patch.dict(os.environ):
            del os.environ["CLAUDE_ENV_FILE"]
            self.start(self.worktree)
        self.assertEqual(self.mise_calls(), [])

    def test_without_mise_nothing_is_written(self):
        os.unlink(self.box.fakes / "mise")
        with self.assertRaisesRegex(pepfleet.FleetError, "mise is not installed: run fleet_setup"):
            self.start(self.worktree)
        self.assertFalse(self.env_file.exists())

    def test_a_failing_mise_is_one_line_on_stderr_and_never_blocks(self):
        (self.box.root / "mise-fails").touch()
        for event in ({"hook_event_name": "SessionStart", "cwd": str(self.worktree)}, "not json"):
            result = subprocess.run([sys.executable, str(TOOLCHAIN_HOOK)], capture_output=True, text=True,
                                    input=event if isinstance(event, str) else json.dumps(event), timeout=60)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
        self.assertFalse(self.env_file.exists())


if __name__ == "__main__":
    unittest.main()
