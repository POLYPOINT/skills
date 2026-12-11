"""shims/gh and hooks/shim-path.py: gh in a claim's worktree runs with the claim's token, and the session's Bash
commands find the shim first."""

import json
import os
import shlex
import subprocess
import sys
import unittest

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
        self.worktree = self.box.root / "repos" / "work-7-tidy-up"
        (self.worktree / "apis").mkdir(parents=True)
        pepfleet.write_claim({"issue": 7, "branch": "7-tidy-up", "worktree": str(self.worktree)})
        self.broker.claims.add(7)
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
        return subprocess.run(["gh", "pr", "view", "--json", "number"], cwd=cwd or self.worktree / "apis",
                              env=variables, capture_output=True, text=True, timeout=120)

    def ran(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def tokens(self):
        return self.broker.seen("POST", "/v1/donor/token")

    def test_in_a_claims_worktree_gh_runs_with_the_claims_token(self):
        self.serve()
        run = self.ran(self.gh())
        self.assertEqual(run, {"gh": str(self.real), "args": ["pr", "view", "--json", "number"], "token": "tok-7-1"})
        self.assertEqual([entry["query"] for entry in self.tokens()], [{"kind": "github", "issue": "7"}])

    def test_an_empty_gh_token_is_no_token(self):
        self.serve()
        self.assertEqual(self.ran(self.gh(GH_TOKEN=""))["token"], "tok-7-1")

    def test_a_gh_token_the_caller_set_passes_through(self):
        run = self.ran(self.gh(GH_TOKEN="callers"))
        self.assertEqual((run["gh"], run["token"]), (str(self.real), "callers"))
        self.assertEqual(self.tokens(), [])

    def test_outside_every_claims_worktree_gh_runs_unchanged(self):
        for cwd in (self.box.root / "repos", self.box.root):
            run = self.ran(self.gh(cwd=cwd))
            self.assertEqual((run["gh"], run["token"]), (str(self.real), None))
        self.assertEqual(self.tokens(), [])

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
        self.assertEqual((run["gh"], run["token"]), (str(self.real), "tok-7-1"))

    def test_no_gh_but_the_shim_is_one_line(self):
        result = self.gh(cwd=self.box.root, path=[str(SHIMS), os.environ["PATH"]])
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), "gh: no GitHub CLI on PATH besides the pep-fleet shim (brew install gh)")


class ShimPathHookTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.env_file = self.box.root / "claude-env"

    def hook(self, root=ROOT, **env):
        variables = dict(os.environ, CLAUDE_ENV_FILE=str(self.env_file), CLAUDE_PLUGIN_ROOT=str(root), **env)
        result = subprocess.run([sys.executable, str(SHIM_PATH)], input="{}", env=variables, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        return result

    def sourced_gh(self):
        script = f"source {shlex.quote(str(self.env_file))} && command -v gh"
        return subprocess.run(["/bin/bash", "-c", script], env=os.environ, capture_output=True, text=True).stdout.strip()

    def test_the_hook_puts_the_shims_ahead_of_path_once(self):
        self.hook()
        self.hook()
        self.assertEqual(self.env_file.read_text(), f'export PATH={SHIMS}:"$PATH"\n')
        self.assertEqual(self.sourced_gh(), str(SHIMS / "gh"))

    def test_a_plugin_root_with_a_space_is_quoted(self):
        root = self.box.root / "plugin cache" / "pep-fleet"
        root.parent.mkdir()
        os.symlink(ROOT, root)
        self.hook(root=root)
        self.assertEqual(self.env_file.read_text(), f"export PATH='{root}/shims':\"$PATH\"\n")
        self.assertEqual(self.sourced_gh(), str(root / "shims" / "gh"))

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
