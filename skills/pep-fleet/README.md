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

| Tool              | What it does                                                                                                                                                                                                                                                                                              |
| :---------------- | :-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fleet_setup`     | Checks Homebrew, Tailscale, a Docker engine, gh, git-lfs, the `vinculum` checkout (default `~/repos/vinculum`, or `PEP_FLEET_CHECKOUT`) and mise, and installs only what is missing, then runs `mise install` in the checkout for the toolchain it pins. One line per step: present, installed or failed. |
| `fleet_health`    | One PASS or FAIL line per check: tailnet login, broker, tool versions against the checkout's pin, the toolchain the checkout pins for mise (each tool installed and active at its version), `docker info`, free disk, a clean checkout on `main`, a read token. Then the capabilities the machine offers. |
| `fleet_take_task` | Claims a task through the broker, with no argument the next free one, with `issue` that issue, with `feature` the next free one under that feature, makes its worktree beside the checkout and runs `mise install` there.                                                                                 |
| `fleet_status`    | Who the broker sees you as, where it is, and your claims with their worktree and SSH key.                                                                                                                                                                                                                 |
| `fleet_release`   | Releases a claim and deletes its SSH key pair. The worktree stays.                                                                                                                                                                                                                                        |

A SessionStart hook puts the toolchain mise resolves on the session's `PATH`, with `JAVA_HOME` and the other variables of `mise env`, when the session starts in the checkout or in a claim's worktree, and leaves every other directory alone. A PostToolUse hook renews the lease of the claim whose worktree the session works in.

## Tokens and git

The broker mints every token; the MCP server keeps them in memory and hands them out over a socket only you can open. Nothing is written to disk.

- `git-credential-pepfleet` gives git a read-only token for github.com, for clones and fetches.
- `git-remote-pepfleet` pushes: a task worktree's push URL is `pepfleet::<issue>`, so `git push origin <branch>` sends a bundle of the branch to the broker, which pushes it. `--force-with-lease` forces. When the pushed commits add Git LFS pointers, the LFS objects the worktree holds go along with the bundle, and the broker uploads the ones GitHub lacks before it pushes.
- `git-lfs-pepfleet` is the LFS transfer agent of a task worktree's `lfs.pushurl`: it answers git-lfs's pre-push uploads as done without sending anything, since `git-remote-pepfleet` carries the objects, and stops a push to any remote but `origin`, which would arrive without them. Downloads keep the checkout's endpoint: `lfs.url` and the read-only token, or in a checkout cloned over SSH your own GitHub credentials.
- `pep-fleet-token github [--issue <n>]` and `pep-fleet-token ado` print a token, for `GH_TOKEN` and the like.

Each of them needs a running Claude Code session with the plugin, which runs the MCP server.

## State

`${XDG_STATE_HOME:-~/.local/state}/pep-fleet/`, readable by you only: the broker's address, the checkout, your claims, their SSH keys and the server sockets. `PEP_FLEET_BROKER` names the broker instead of searching the tailnet for it.

## Tests

Python 3.9 or newer, standard library only:

```
cd skills/pep-fleet && python3 -m unittest
```
