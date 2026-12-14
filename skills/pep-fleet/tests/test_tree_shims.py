"""shims/deploymate and shims/fleet-secret: each runs the vinculum tree's own CLI, the one in the git top level of
the working directory when that is the checkout or one of its worktrees, else the one in the worktree of the claim
DEPLOYMATE_ISSUE names."""

import json
import os
import subprocess
import sys
import unittest

from tests.support import ROOT, FleetCase, pepfleet

SHIMS = ROOT / "shims"
COMMANDS = {"deploymate": "_fleet/deploymate/deploymate", "fleet-secret": "_fleet/openbao/fleet-secret"}

# The tree's CLI: it prints what it was run with and exits with TREE_EXIT.
CLI = r'''#!{python}
import json, os, sys
print(json.dumps({{"cli": __file__, "args": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd()}}))
raise SystemExit(int(os.environ.get("TREE_EXIT", "0")))
'''


class TreeShimTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.worktree = self.box.root / "repos" / "work-7-tidy-up"
        self.box.git("worktree", "add", "-q", "-b", "7-tidy-up", str(self.worktree), cwd=self.box.checkout)
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree)})
        for tree in (self.box.checkout, self.worktree):
            for relative in COMMANDS.values():
                self.cli(tree, relative)

    def cli(self, tree, relative):
        path = tree / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(CLI.format(python=sys.executable))
        path.chmod(0o755)

    def shim(self, name, cwd, *args, stdin="", **env):
        variables = {key: value for key, value in os.environ.items() if key != "DEPLOYMATE_ISSUE"}
        variables.update(env)
        return subprocess.run([str(SHIMS / name), *args], cwd=cwd, input=stdin, env=variables, capture_output=True,
                              text=True, timeout=60)

    def ran(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def refused(self, result, name, reason):
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertEqual(result.stderr, f"{name}: the pep-fleet shim has no {COMMANDS[name]} to run: {reason}\n")

    def test_in_a_claims_worktree_the_shim_runs_the_worktrees_cli_with_its_arguments_stdin_and_exit_code(self):
        cwd = self.worktree / "_fleet"
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                result = self.shim(name, cwd, "run", "a b", "--", "-x", "", stdin="secret\nlines\n", TREE_EXIT="3")
                self.assertEqual((result.returncode, result.stderr), (3, ""))
                self.assertEqual(json.loads(result.stdout),
                                 {"cli": str(self.worktree / relative), "args": ["run", "a b", "--", "-x", ""],
                                  "stdin": "secret\nlines\n", "cwd": str(cwd.resolve())})

    def test_in_the_checkout_the_shim_runs_the_checkouts_cli_whatever_claim_the_session_names(self):
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                run = self.ran(self.shim(name, self.box.checkout / "_fleet", "list", DEPLOYMATE_ISSUE="7"))
                self.assertEqual((run["cli"], run["args"]), (str(self.box.checkout / relative), ["list"]))

    def test_outside_git_or_in_another_repository_the_shim_runs_the_cli_of_the_claim_deploymate_issue_names(self):
        other = self.box.root / "other"
        self.box.git("init", "-q", str(other))
        for cwd in (self.box.root, other):
            for name, relative in COMMANDS.items():
                with self.subTest(cwd=cwd.name, name=name):
                    run = self.ran(self.shim(name, cwd, "status", DEPLOYMATE_ISSUE="7"))
                    self.assertEqual((run["cli"], run["args"]), (str(self.worktree / relative), ["status"]))

    def test_another_repositorys_file_of_that_name_never_runs(self):
        other = self.box.root / "other"
        self.box.git("init", "-q", str(other))
        for relative in COMMANDS.values():
            self.cli(other, relative)
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                self.refused(self.shim(name, other), name, f"{other} is in no tree of the vinculum checkout that "
                             f"holds {relative}, and DEPLOYMATE_ISSUE names no claim")
                run = self.ran(self.shim(name, other, "list", DEPLOYMATE_ISSUE="7"))
                self.assertEqual(run["cli"], str(self.worktree / relative))

    def test_outside_a_tree_without_deploymate_issue_the_shim_says_so(self):
        for issue in ({}, {"DEPLOYMATE_ISSUE": " "}):
            for name, relative in COMMANDS.items():
                with self.subTest(issue=issue, name=name):
                    self.refused(self.shim(name, self.box.root, **issue), name,
                                 f"{self.box.root} is in no tree of the vinculum checkout that holds {relative}, and "
                                 "DEPLOYMATE_ISSUE names no claim")

    def test_an_issue_this_machine_holds_no_claim_on_is_refused(self):
        for issue in ("8", "seven"):
            for name, relative in COMMANDS.items():
                with self.subTest(issue=issue, name=name):
                    self.refused(self.shim(name, self.box.root, DEPLOYMATE_ISSUE=issue), name,
                                 f"{self.box.root} is in no tree of the vinculum checkout that holds {relative}, and this "
                                 f"machine holds no claim on DEPLOYMATE_ISSUE={issue}")

    def test_a_claims_worktree_without_the_cli_is_refused(self):
        for relative in COMMANDS.values():
            os.unlink(self.worktree / relative)
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                self.refused(self.shim(name, self.box.root, DEPLOYMATE_ISSUE="7"), name,
                             f"the worktree of the claim on #7, {self.worktree}, holds no {relative}")
                # In the worktree itself the checkout's CLI is not taken either.
                self.refused(self.shim(name, self.worktree, DEPLOYMATE_ISSUE="7"), name,
                             f"the worktree of the claim on #7, {self.worktree}, holds no {relative}")

    def test_a_cli_that_does_not_start_is_exit_126_and_one_line(self):
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                (self.worktree / relative).chmod(0o644)
                result = self.shim(name, self.worktree)
                self.assertEqual((result.returncode, result.stdout), (126, ""))
                self.assertEqual(result.stderr, f"{name}: {self.worktree / relative} did not start: Permission denied\n")

    def test_the_shims_are_executable_and_name_their_command(self):
        for name, relative in COMMANDS.items():
            with self.subTest(name=name):
                shim = SHIMS / name
                text = shim.read_text()
                self.assertTrue(os.access(shim, os.X_OK))
                self.assertIn(f'pepfleet.exec_tree_command("{name}", "{relative}", sys.argv)', text)
                self.assertEqual(text.splitlines()[0], "#!/usr/bin/env python3")


if __name__ == "__main__":
    unittest.main()
