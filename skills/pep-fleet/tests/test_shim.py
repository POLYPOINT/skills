"""shims/gh and hooks/shim-path.py: gh in a claim's worktree runs with the claim's token, and the session's Bash
commands find the shim first."""

import json
import os
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

from tests.support import ROOT, FleetCase, ServerProcess, pepfleet

SHIMS = ROOT / "shims"
SHIM_PATH = ROOT / "hooks" / "shim-path.py"

# The real gh: it prints what it was run with.
REAL = r'''#!{python}
import json, os, sys
print(json.dumps({{"gh": __file__, "args": sys.argv[1:], "token": os.environ.get("GH_TOKEN")}}))
'''

# A wrapper like the fleet hosts' gh: it runs the first gh on PATH other than itself, with exec.
WRAPPER = r'''#!/bin/sh
IFS=:
for directory in $PATH; do
  if [ -x "$directory/gh" ] && [ "$directory/gh" != "$0" ]; then
    exec "$directory/gh" "$@"
  fi
done
exit 1
'''


class ShimTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.box.make_github()
        self.box.clone()
        self.box.fake("mise")  # a take runs mise install in the worktree
        text, failed = self.fleet.call("fleet_take_task", {"issue": 7})
        self.assertFalse(failed, text)
        self.worktree = Path(pepfleet.read_claim(7)["worktree"])
        self.taken = len(self.tokens())  # the take's own token, for the issue's title
        self.brew = self.box.root / "brew"
        self.brew.mkdir()
        self.real = self.write(self.brew / "gh", REAL.format(python=sys.executable))

    def write(self, path, text):
        path.write_text(text)
        path.chmod(0o755)
        return path

    def serve(self):
        server = ServerProcess(dict(os.environ))
        self.addCleanup(server.stop)

    def gh(self, cwd=None, path=None, **env):
        variables = dict(os.environ, PATH=os.pathsep.join(path or [str(SHIMS), str(self.brew), os.environ["PATH"]]),
                         **env)
        return subprocess.run(["gh", "pr", "view", "--json", "number"], cwd=cwd or self.worktree / "_fleet",
                              env=variables, capture_output=True, text=True, timeout=120)

    def ran(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def tokens(self):
        return self.broker.seen("POST", "/v1/donor/token")

    def asked(self):
        """The token requests since the take."""
        return [entry["query"] for entry in self.tokens()[self.taken:]]

    def move(self):
        """The worktree, moved with `git worktree move`."""
        moved = self.box.root / "elsewhere" / "work-7"
        moved.parent.mkdir()
        self.box.git("worktree", "move", str(self.worktree), str(moved), cwd=self.box.checkout)
        return moved

    def test_in_a_claims_worktree_gh_runs_with_the_claims_token(self):
        self.serve()
        run = self.ran(self.gh())
        self.assertEqual(run, {"gh": str(self.real), "args": ["pr", "view", "--json", "number"],
                               "token": f"tok-7-{self.broker.minted}"})
        self.assertEqual(self.asked(), [{"kind": "github", "issue": "7"}])

    def test_a_worktree_moved_elsewhere_runs_gh_with_the_claims_token(self):
        moved = self.move()
        self.assertEqual(pepfleet.read_claim(7)["worktree"], str(self.worktree))
        self.serve()
        self.assertEqual(self.ran(self.gh(cwd=moved / "_fleet"))["token"], f"tok-7-{self.broker.minted}")
        self.assertEqual(self.asked(), [{"kind": "github", "issue": "7"}])

    def test_a_repository_nested_in_the_worktree_runs_gh_with_the_claims_token(self):
        nested = self.worktree / "_fleet" / "nested"
        self.box.git("init", "-q", str(nested))
        self.serve()
        self.assertEqual(self.ran(self.gh(cwd=nested))["token"], f"tok-7-{self.broker.minted}")

    def test_an_empty_gh_token_is_no_token(self):
        self.serve()
        self.assertEqual(self.ran(self.gh(GH_TOKEN=""))["token"], f"tok-7-{self.broker.minted}")

    def test_a_gh_token_the_caller_set_passes_through_in_the_worktree_and_moved(self):
        runs = [self.ran(self.gh(GH_TOKEN="callers"))]
        runs.append(self.ran(self.gh(cwd=self.move(), GH_TOKEN="callers")))
        self.assertEqual([(run["gh"], run["token"]) for run in runs], [(str(self.real), "callers")] * 2)
        self.assertEqual(self.asked(), [])

    def test_the_checkout_and_directories_outside_git_run_gh_unchanged(self):
        for cwd in (self.box.checkout, self.box.root / "repos", self.box.root):
            run = self.ran(self.gh(cwd=cwd))
            self.assertEqual((run["gh"], run["token"]), (str(self.real), None))
        self.assertEqual(self.asked(), [])

    def test_a_released_claims_worktree_runs_gh_unchanged_where_it_was_left_or_moved(self):
        text, failed = self.fleet.call("fleet_release", {"issue": 7})
        self.assertFalse(failed, text)
        self.assertEqual(self.box.git("config", "--get", "remote.origin.pushurl", cwd=self.worktree), "pepfleet::7")
        runs = [self.ran(self.gh())]
        runs.append(self.ran(self.gh(cwd=self.move())))
        self.assertEqual([(run["gh"], run["token"]) for run in runs], [(str(self.real), None)] * 2)
        self.assertEqual(self.asked(), [])

    def test_a_directory_git_cannot_read_stops_gh_while_a_claim_is_held(self):
        moved = self.move()
        self.box.checkout.rename(self.box.root / "repos" / "vinculum-renamed")  # the moved worktree's git dir with it
        result = self.gh(cwd=moved)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("gh: the pep-fleet shim cannot tell whether this is a claim's "
                                                 "worktree: "), result.stderr)
        self.assertIn("git config --get-all exited 128: fatal: not a git repository", result.stderr)
        pepfleet.forget_claim(7)
        self.assertEqual(self.ran(self.gh(cwd=moved))["token"], None)

    def test_without_a_running_mcp_server_gh_does_not_run(self):
        result = self.gh()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("gh: no token for the claim on #7, so gh does not run: no pep-fleet MCP server runs",
                      result.stderr)

    def test_a_claim_the_broker_refuses_a_token_for_stops_gh(self):
        self.broker.claims.discard(7)
        self.serve()
        result = self.gh()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("no live claim of yours on #7", result.stderr)

    def test_the_shim_skips_itself_on_path_twice_or_through_a_link(self):
        linked = self.box.root / "linked"
        linked.mkdir()
        os.symlink(SHIMS / "gh", linked / "gh")
        run = self.ran(self.gh(cwd=self.box.root, path=[str(SHIMS), str(linked), str(SHIMS), str(self.brew),
                                                         os.environ["PATH"]]))
        self.assertEqual(run["gh"], str(self.real))

    def test_a_wrapper_that_runs_the_first_other_gh_ends_at_the_real_one(self):
        wrapped = self.box.root / "wrapped"
        wrapped.mkdir()
        self.write(wrapped / "gh", WRAPPER)
        self.serve()
        run = self.ran(self.gh(path=[str(SHIMS), str(wrapped), str(self.brew), os.environ["PATH"]]))
        self.assertEqual((run["gh"], run["token"]), (str(self.real), f"tok-7-{self.broker.minted}"))

    def test_no_gh_but_the_shim_is_one_line(self):
        result = self.gh(cwd=self.box.root, path=[str(SHIMS), os.environ["PATH"]])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "gh: no GitHub CLI on PATH besides the pep-fleet shim (brew install gh)")


class ShimPathHookTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.env_file = self.box.root / "claude-env"

    def hook(self, root=ROOT):
        variables = dict(os.environ, CLAUDE_ENV_FILE=str(self.env_file), CLAUDE_PLUGIN_ROOT=str(root))
        result = subprocess.run([sys.executable, str(SHIM_PATH)], input="{}", env=variables, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def sourced_command(self, name="gh"):
        script = f"source {shlex.quote(str(self.env_file))} && command -v {name}"
        return subprocess.run(["/bin/bash", "-c", script], env=os.environ, capture_output=True, text=True).stdout.strip()

    def test_the_hook_puts_the_shims_ahead_of_path_once(self):
        self.hook()
        self.hook()
        self.assertEqual(self.env_file.read_text(), f'export PATH={SHIMS}:"$PATH"\n')
        for name in ("gh", "deploymate", "fleet-secret"):
            self.assertEqual(self.sourced_command(name), str(SHIMS / name))

    def test_a_plugin_root_with_a_space_is_quoted(self):
        root = self.box.root / "plugin cache" / "pep-fleet"
        root.parent.mkdir()
        os.symlink(ROOT, root)
        self.hook(root=root)
        self.assertEqual(self.env_file.read_text(), f"export PATH='{root}/shims':\"$PATH\"\n")
        self.assertEqual(self.sourced_command(), str(root / "shims" / "gh"))

    def test_the_line_goes_after_another_hooks_unterminated_line(self):
        self.env_file.write_text("export OTHER=1")
        self.hook()
        self.assertEqual(self.env_file.read_text().splitlines(), ["export OTHER=1", f'export PATH={SHIMS}:"$PATH"'])

    def test_without_an_env_file_the_hook_does_nothing(self):
        result = subprocess.run([sys.executable, str(SHIM_PATH)], input="{}", env=dict(os.environ),
                                capture_output=True, text=True, timeout=60)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertFalse(self.env_file.exists())


if __name__ == "__main__":
    unittest.main()
