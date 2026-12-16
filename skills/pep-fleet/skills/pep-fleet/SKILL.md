---
name: pep-fleet
description: Use when a developer wants to take a PEP fleet task on their own Mac, set the Mac up for fleet tasks, have setup use their existing p2 or ansible checkouts instead of cloning them, check whether it is ready, claim the next free task, a named issue or the next task under a feature, list the claims it holds, wait until one stops, or release one and remove its worktree. Says which pep-fleet MCP tool to call, fleet_setup, fleet_health, fleet_take_task, fleet_status, fleet_wait or fleet_release, and in which order.
metadata:
  version: '0.7.0'
---

# pep-fleet

The pep-fleet MCP server does the work. Call its tools in this order, and relay what they print:

1. `fleet_setup`, once per Mac. A line that fails names what the developer does in their own terminal or in the Tailscale app; relay it and stop until they have done it. When the developer has checkouts of `p2` or `ansible` already, or of another repo the checkout's reference note lists, pass their paths as `references`, `{"p2": "<path>", "ansible": "<path>"}`: setup checks that each is that repo's checkout, records it and clones nothing for it, and a claim's sessions read it there. `""` for a repo forgets its recorded path. The reference repo lines stop nothing: one that was not recorded or not cloned says why, and the developer can give a corrected path, clone it into `~/repos/` with their own Azure DevOps login, or run `fleet_setup` again once that login works.
2. `fleet_health`, before the first task and whenever a task fails for the machine's sake. Go on only when no line reads FAIL. A WARN line, a reference repo that is missing or a recorded checkout that is gone, is relayed and stops nothing: a task that needs it hands back at that step. The last line names the capabilities the broker hands tasks for: `docker`, and `deploymate` once the `envs` line (the broker's DeployMate env routes) and the `env reach` line (an env VM answering on ports 22 and 1521 over the tailnet, or no env VM online yet) pass.
3. `fleet_take_task`: without an argument for the next free task, with `issue` for a named issue, with `feature` for the next free task under a feature. Hand its last lines to the developer as they are: the worktree, and the prompt to start Claude Code there with. A `node_modules` line that says they were not prepared stops nothing: relay it with the command it names. The prompt carries the claim's session id, which the `task` skill needs to run on the broker's claim; never shorten it.
4. `fleet_status` lists the claims this Mac holds; `fleet_wait` with `issues` returns when one of them stops, or after its `timeout` (300 s by default, 600 s at most); `fleet_release` with `issue` gives one back, and with `remove_worktree: true` also removes its worktree and branch when the worktree is clean, on the claim's branch and pushed. Relay what the release says happens to the issue next, and why a worktree stayed.

The task itself runs from the worktree, by the skills of the checkout it belongs to, not from this skill.

For DeployMate tasks a session started in a claim's worktree has `DEPLOYMATE_BROKER_URL`, `DEPLOYMATE_ISSUE`, `DEPLOYMATE_SSH_KEY` and `DEPLOYMATE_SESSION` set, which put the checkout's `deploymate` CLI in broker mode; no other directory has them. The plugin's `deploymate` and `fleet-secret` shims run the tree's own `_fleet/deploymate/deploymate` and `_fleet/openbao/fleet-secret`. Besides the two health lines, the Mac needs `ssh`, a public IPv4 address the CLI can look up, and for `deploy` Java, zsh, jq and the Oracle JDBC driver in `~/.m2`; the plugin's README says more.
