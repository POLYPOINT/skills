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

| Tool              | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| :---------------- | :------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `fleet_setup`     | Checks Homebrew, Tailscale, a Docker engine, gh, git-lfs, the `vinculum` checkout (default `~/repos/vinculum`, or `PEP_FLEET_CHECKOUT`) and mise, and installs only what is missing, then runs `mise install` in the checkout for the toolchain it pins. One line per step: present, installed or failed.                                                                                                                                                           |
| `fleet_health`    | One PASS or FAIL line per check: tailnet login, broker, tool versions against the checkout's pin, the toolchain the checkout pins for mise (each tool installed and active at its version), `docker info`, free disk, a clean checkout on `main`, a read token. Then the capabilities the machine offers.                                                                                                                                                           |
| `fleet_take_task` | Claims a task through the broker, with no argument the next free one, with `issue` that issue, with `feature` the next free one under that feature. Makes its worktree beside the checkout, from the issue's base branch, runs `mise install` there, and makes a fresh SSH key pair for a new claim. Answers with the prompt that starts the checkout's `task` skill on the claim, or, when the claim was released while it worked, says so and keeps the worktree. |
| `fleet_status`    | Who the broker sees you as, where it is, your claims with their worktree and SSH key, and the usage reports still to send.                                                                                                                                                                                                                                                                                                                                          |
| `fleet_release`   | Releases a claim, says what the broker does with the issue next, deletes the claim's SSH key pair and sends the broker what the claim's sessions spent ("Usage reports" below). The worktree stays. It gives the broker up to 300 s to answer the release, as the broker deletes the claim's DeployMate envs first; after a timeout, run it again.                                                                                                                  |

Two SessionStart hooks prepare the session's Bash commands: one puts the plugin's `shims/` ahead of PATH, the other puts the toolchain mise resolves on PATH, with `JAVA_HOME` and the other variables of `mise env`, when the session starts in the checkout or in a claim's worktree, and leaves every other directory alone. A PostToolUse hook renews the lease of the claim whose worktree the session works in, and notes the lease's new end for the usage report. After the task skill's `claim.py release` it notes the release as the claim's end and renews that claim no more.

## Tokens and git

The broker mints every token; the MCP server keeps them in memory and hands them out over a socket only you can open. Nothing is written to disk.

- `git-credential-pepfleet` gives git a read-only token for github.com, for clones and fetches. `fleet_setup` sets it and the LFS URL in a checkout cloned over HTTPS, the one it clones included. A checkout you cloned over SSH keeps your own GitHub credentials for git and LFS; its task worktrees push through the broker all the same.
- `git-remote-pepfleet` pushes: a task worktree's push URL is `pepfleet::<issue>`, so `git push origin <branch>`, or `git push origin HEAD` on the branch, sends a bundle of the branch to the broker, which pushes it. `--force-with-lease` forces. The broker pushes the claim's branch and no tag, so the worktree turns `push.followTags` off. A refused push says the broker's reason, a bundle over its size limit included. When the pushed commits add Git LFS pointers, the LFS objects the worktree holds go along with the bundle, and the broker uploads the ones GitHub lacks before it pushes.
- `git-lfs-pepfleet` is the LFS transfer agent of a task worktree's `lfs.pushurl`: it answers git-lfs's pre-push uploads as done without sending anything, since `git-remote-pepfleet` carries the objects, and stops a push to any remote but `origin`, which would arrive without them. Downloads keep the checkout's endpoint: `lfs.url` and the read-only token, or in a checkout cloned over SSH your own GitHub credentials.
- `shims/gh` runs gh with the claim's token in a claim's worktree, so the PR and issue calls act as the fleet App and never with your saved gh login. A claim's worktree is the one at the path the claim was taken with, or, wherever `git worktree move` put it, a worktree whose origin push URL is `pepfleet::<issue>`, as long as the claim's record is on this machine. Without the token it exits 1 and gh does not run, as it does where git cannot read the directory's config while you hold a claim. A `GH_TOKEN` you set, any directory outside a claim's worktree or outside git, and the worktree of a claim `fleet_release` released get gh unchanged.
- `pep-fleet-token github [--issue <n>]` and `pep-fleet-token ado` print a token, for `GH_TOKEN` and the like.

Each of them needs a running Claude Code session with the plugin, which runs the MCP server. Claude Code puts the plugin's `bin/` on PATH after your own directories, so the gh shim comes in through the SessionStart hook instead; in a terminal of your own, put `shims/` ahead of PATH yourself.

## Usage reports

A task on your Mac runs on your own Claude account, so the fleet learns what it cost only from this plugin. `fleet_release` sums what the claim's sessions spent and sends it to the broker. A claim that ended without `fleet_release`, because `claim.py release` released it, its lease ran out or the Mac was off, gets its report at the next start of the MCP server after its end, in the background, as long as Claude Code still keeps the transcripts (30 days by default).

The report is `POST /v1/donor/claims/<issue>/usage` with this JSON and nothing else:

| Field                                 | What it holds                                                                                         |
| :------------------------------------ | :---------------------------------------------------------------------------------------------------- |
| `claimed_at`                          | the start of the claim's window, as the broker's claim answer named it                                |
| `sessions`                            | the number of sessions with a counted message                                                         |
| `first_message_at`, `last_message_at` | the times of the first and the last counted message, in whole seconds; null when none counts          |
| `models`                              | per Claude model id the `input`, `output`, `cache_read`, `cache_write_5m` and `cache_write_1h` tokens |

Only counts, times and model ids leave the Mac: no prompt, text, path, file name or session id.

What counts is each assistant message, from the claim's start to its release by `fleet_release` or `claim.py release`, whichever came first, or for a lapsed claim to the end of its lease, of every session that began in the claim's worktree or a directory below it. Such a session counts with its subagents, wherever they and it work later. Claude Code writes a message once per content block, and each message counts once. A message without usage, or of a model that is no Claude model id, such as Claude Code's `<synthetic>`, does not count. A transcript older than the 1-hour cache splits no cache writes, and they count as 5-minute. The plugin learns of a `claim.py release` from claim.py's line that it released the claim, and ends the sum at the time the broker released it, which claim.py prints on the line before; with an older broker, which prints no time, at the end of the Bash call that ran claim.py. A release whose output the session does not get back, such as one sent to `/dev/null` or run in the background, does not end the sum, and a later `fleet_release` or the lease's end does.

What the sum misses:

- a session that began outside the worktree and then worked in it, such as one started in the checkout;
- a session of a Claude Code with another `CLAUDE_CONFIG_DIR` than the MCP server's;
- transcripts Claude Code deleted before the first report.

A report the broker does not take, for want of a broker, a timeout or an error, is sent again unchanged at the next start of a server, and `fleet_status` lists it until then. One the broker refuses (HTTP 400 or 403) is not sent again. A renewal after a lapsed lease moves the window's end, and the longer span is summed again. No renewal moves it past a release noted on the window, also when the broker answered the renewal before the release and this machine noted it after, as `fleet_take_task` notes its renewal only once the worktree is made. A `fleet_take_task` that asked for the claim after the release was noted and got the same window back shows that the release ended another claim, as when the hook of a `claim.py release` ran only after a later claim was taken: the window runs on, up to a release noted after the take asked. A report sent before `fleet_take_task` noted the claim's worktree, by a `fleet_release` that came first, summed no session, and the next start of a server sums the span again. A claim taken before the broker kept claim windows has none, and gets no report.

## State

`${XDG_STATE_HOME:-~/.local/state}/pep-fleet/`, readable by you only: the broker's address, the checkout, your claims, their SSH keys, the server sockets, and each claim's window with the state of its usage report and the report sent first (`usage.json`), which outlives the claim's release. `PEP_FLEET_BROKER` names the broker instead of searching the tailnet for it.

## Tests

Python 3.9 or newer, standard library only:

```
cd skills/pep-fleet && python3 -m unittest
```
