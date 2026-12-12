---
name: pep-fleet
description: Use when a developer wants to take a PEP fleet task on their own Mac, set the Mac up for fleet tasks, check whether it is ready, claim the next free task, a named issue or the next task under a feature, list the claims it holds or release one. Says which pep-fleet MCP tool to call, fleet_setup, fleet_health, fleet_take_task, fleet_status or fleet_release, and in which order.
metadata:
  version: '0.2.0'
---

# pep-fleet

The pep-fleet MCP server does the work. Call its tools in this order, and relay what they print:

1. `fleet_setup`, once per Mac. A line that fails names what the developer does in their own terminal or in the Tailscale app; relay it and stop until they have done it.
2. `fleet_health`, before the first task and whenever a task fails for the machine's sake. Go on only when every line reads PASS.
3. `fleet_take_task`: without an argument for the next free task, with `issue` for a named issue, with `feature` for the next free task under a feature. Hand its last lines to the developer as they are: the worktree, and the prompt to start Claude Code there with. The prompt carries the claim's session id, which the `task` skill needs to run on the broker's claim; never shorten it.
4. `fleet_status` lists the claims this Mac holds; `fleet_release` with `issue` gives one back. Relay what the release says happens to the issue next.

The task itself runs from the worktree, by the skills of the checkout it belongs to, not from this skill.
