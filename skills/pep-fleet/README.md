# pep-fleet

Take PEP fleet tasks on your own Mac. The plugin is a thin client: it sets the machine up, checks it, claims a task through the fleet's broker and makes the task's worktree. Everything with substance comes after the login, from the broker and from the private `vinculum` checkout, whose own skills run the task.

## Install

You need macOS, Claude Code, and the Tailscale client logged in with your company login.

```
/plugin marketplace add POLYPOINT/skills
/plugin install pep-fleet@polypoint-skills
```

Restart Claude Code, then ask it to run `fleet_setup`.

## Tools

| Tool              | What it does                                                                                                                                                                                                                                                                                                                                      |
| :---------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `fleet_setup`     | Checks Homebrew, Tailscale, a Docker engine, gh, git-lfs, the `vinculum` checkout (default `~/repos/vinculum`, or `PEP_FLEET_CHECKOUT`) and mise, and installs only what is missing. One line per step: present, installed or failed.                                                                                                             |
| `fleet_health`    | One PASS or FAIL line per check: tailnet login, broker, tool versions against the checkout's pin, `docker info`, free disk, a clean checkout on `main`, a read token. Then the capabilities the machine offers.                                                                                                                                   |
| `fleet_take_task` | Claims a task through the broker, with no argument the next free one, with `issue` that issue, with `feature` the next free one under that feature. Makes its worktree beside the checkout, from the issue's base branch, and a fresh SSH key pair for a new claim. Answers with the prompt that starts the checkout's `task` skill on the claim. |
| `fleet_status`    | Who the broker sees you as, where it is, and your claims with their worktree and SSH key.                                                                                                                                                                                                                                                         |
| `fleet_release`   | Releases a claim, says what the broker does with the issue next, and deletes the claim's SSH key pair. The worktree stays.                                                                                                                                                                                                                        |

A SessionStart hook puts the plugin's `shims/` ahead of PATH for the session's Bash commands, and a PostToolUse hook renews the lease of the claim whose worktree the session works in.

## Tokens and git

The broker mints every token; the MCP server keeps them in memory and hands them out over a socket only you can open. Nothing is written to disk.

- `git-credential-pepfleet` gives git a read-only token for github.com, for clones and fetches. `fleet_setup` sets it and the LFS URL in a checkout cloned over HTTPS, the one it clones included. A checkout you cloned over SSH keeps your own GitHub credentials for git and LFS; its task worktrees push through the broker all the same.
- `git-remote-pepfleet` pushes: a task worktree's push URL is `pepfleet::<issue>`, so `git push origin <branch>`, or `git push origin HEAD` on the branch, sends a bundle of the branch to the broker, which pushes it. `--force-with-lease` forces. The broker pushes the claim's branch and no tag, so the worktree turns `push.followTags` off. A refused push says the broker's reason, a bundle over its size limit included.
- `shims/gh` runs gh with the claim's token in a claim's worktree, so the PR and issue calls act as the fleet App and never with your saved gh login. A claim's worktree is the one at the path the claim was taken with, or, wherever `git worktree move` put it, a worktree whose origin push URL is `pepfleet::<issue>`, as long as the claim's record is on this machine. Without the token it exits 1 and gh does not run, as it does where git cannot read the directory's config while you hold a claim. A `GH_TOKEN` you set, any directory outside a claim's worktree or outside git, and the worktree of a claim `fleet_release` released get gh unchanged.
- `pep-fleet-token github [--issue <n>]` and `pep-fleet-token ado` print a token, for `GH_TOKEN` and the like.

Each of them needs a running Claude Code session with the plugin, which runs the MCP server. Claude Code puts the plugin's `bin/` on PATH after your own directories, so the gh shim comes in through the SessionStart hook instead; in a terminal of your own, put `shims/` ahead of PATH yourself.

## State

`${XDG_STATE_HOME:-~/.local/state}/pep-fleet/`, readable by you only: the broker's address, the checkout, your claims, their SSH keys and the server sockets. `PEP_FLEET_BROKER` names the broker instead of searching the tailnet for it.

## Tests

Python 3.9 or newer, standard library only:

```
cd skills/pep-fleet && python3 -m unittest
```
