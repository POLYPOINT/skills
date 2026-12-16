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

| Tool              | What it does                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| :---------------- | :--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `fleet_setup`     | Checks Homebrew, Tailscale, a Docker engine, gh, git-lfs, the `vinculum` checkout (default `~/repos/vinculum`, or `PEP_FLEET_CHECKOUT`) and mise, and installs only what is missing, then runs `mise install` in the checkout for the toolchain it pins, and for the reference repos `p2` and `ansible` records the checkouts of yours that you give it in `references`, or clones each one that is missing into `~/repos` ("Reference repos" below). One line per step: present, installed or failed; a reference repo it cannot record or clone fails no setup.                                                                                                                                                                                                                                                            |
| `fleet_health`    | One PASS, FAIL or WARN line per check: tailnet login, broker, the versions of Claude Code and Codex against the checkout's pin (a newer one passes and the line says so, an older one fails), the toolchain the checkout pins for mise (each tool installed and active at its version), `docker info`, the broker's DeployMate env routes (`envs`), the reach to an env VM (`env reach`), free disk, a clean checkout on `main`, a read token, the reference repos at their recorded paths or in `~/repos`. Only the reference repos warn, and a warning fails nothing. Then the capabilities the machine offers: `docker` when `docker info` passes, `deploymate` when `envs` and `env reach` pass.                                                                                                                         |
| `fleet_take_task` | Claims a task through the broker, with no argument the next free one for the capabilities `fleet_health` lists, with `issue` that issue, with `feature` the next free one under that feature. Makes its worktree beside the checkout, from the issue's base branch, runs `mise install` there, prepares its `webapps/node_modules` ("The worktree's node_modules" below), and makes a fresh SSH key pair for a new claim. When GitHub does not give the issue's title, the claim stays and a new branch is named `<issue>-task`. A take that renews a claim keeps the worktree and branch it was taken with, as long as the worktree is still on that branch. Answers with the prompt that starts the checkout's `task` skill on the claim, or, when the claim was released while it worked, says so and keeps the worktree. |
| `fleet_status`    | Who the broker sees you as, where it is, your claims with their worktree and SSH key, and the usage reports still to send.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `fleet_wait`      | Waits until a claim you hold stops, for each issue in `issues`: its record gains `stopped`, as after the task skill's `claim.py release` or a renewal the broker refused, or the record goes, as after `fleet_release`. Answers which claims stopped and why, and which are still held, or that none stopped within `timeout` seconds ("Waiting on a claim" below).                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `fleet_preflight` | In a session started in a claim's worktree, with HEAD on the claim's branch: sends the branch to the broker, which runs the checkout's pre-flight of its tip on the claim's base branch on a machine of its own, and waits for the run's end. With `sha` it reads the run of that commit again instead of starting one. Answers the pass, the failure with the last lines of the run's log, or that the run goes on ("Pre-flights" below).                                                                                                                                                                                                                                                                                                                                                                                   |
| `fleet_release`   | Releases a claim, says what the broker does with the issue next, deletes the claim's SSH key pair and sends the broker what the claim's sessions spent ("Usage reports" below). The worktree stays, unless `remove_worktree` is true and it is clean and pushed ("Removing a worktree" below). It gives the broker up to 300 s to answer the release, as the broker deletes the claim's DeployMate envs first; after a timeout, run it again.                                                                                                                                                                                                                                                                                                                                                                                |

Two SessionStart hooks prepare the session's Bash commands: one puts the plugin's `shims/` ahead of PATH, the other puts the toolchain mise resolves on PATH, with `JAVA_HOME` and the other variables of `mise env`, when the session starts in the checkout or in a claim's worktree, and leaves every other directory alone; in a claim's worktree it also exports the variables of the `deploymate` CLI's broker mode ("DeployMate tasks" below) and a `REFERENCE_REPO_<NAME>` for each reference checkout of your own that `fleet_setup` recorded ("Reference repos" below). A PostToolUse hook renews the lease of the claim whose worktree the session works in, and notes the lease's new end for the usage report. After the task skill's `claim.py release` it notes the release as the claim's end and renews that claim no more.

## The worktree's node_modules

When the worktree has `webapps/package.json`, `fleet_take_task` prepares `webapps/node_modules` after `mise install`, in one of two ways:

- When the worktree's `webapps/package.json` and `webapps/bun.lock` are byte for byte the checkout's, and the checkout has a `webapps/node_modules`, it copies that one copy-on-write: with `/bin/cp -c` on macOS, which clones on APFS, and with `cp --reflink=auto` elsewhere, which copies in full on a file system without reflinks. The copy is made in a directory beside the target and moved there once whole.
- Otherwise it runs `bun install --frozen-lockfile` in `webapps/`, with the bun the worktree pins for mise ahead of PATH and the claim's Azure DevOps token in `PDX_FEED_TOKEN` for the package feed. The token is in bun's environment alone; it is not written, logged or printed, and an error that quotes it shows `<token>`. bun hands its environment to the scripts it runs, as it does for the install command you run by hand: the lifecycle scripts of `webapps/package.json`, such as its `postinstall`, and those of the dependencies bun trusts. The token reads code and packages, and ends with the claim.

Either may take 900 s. A worktree that has a `webapps/node_modules` already, as a renewed claim's may, keeps it as it is. The clone copies the checkout's `node_modules` as it is, and the take fast-forwards a clean checkout's `main` before: a checkout whose `node_modules` was installed for an older `bun.lock` gives the worktree those outdated packages, and `bun install` in the worktree's `webapps/` brings them up to date.

A failure fails no take: it is one line of the answer, `node_modules: not prepared: <why>`, with the command that installs them by hand, and leaves no `webapps/node_modules` of its own behind. The claim, its worktree and the prompt stay. A failed clone is not followed by an install.

## Removing a worktree

`fleet_release` with `remove_worktree: true` removes the claim's worktree with `git worktree remove`, which never forces, and then deletes the claim's branch at the commit it checked, when all three hold:

- it is clean: `git status` lists nothing in it. An untracked file keeps it; a file `.gitignore` covers, such as `node_modules`, does not, and goes with it.
- it is on the claim's branch. One switched to another branch, or to a detached HEAD, stays.
- it is pushed: after a `git fetch --prune` in the checkout, every commit of its HEAD is on a branch of origin. A branch pushed through the broker is, and so is one whose pull request was merged with a merge commit and whose branch was deleted on origin. One that was squashed or rebased into its base branch is not, and stays.

Otherwise the worktree and its branch stay, and the answer says why: the number of changed or untracked paths, the branch it is on, the number of commits on no branch of origin, a fetch that failed, a new claim on the issue that took the worktree while the release ran, or the git error. A commit made in it after the check keeps the branch, and the answer says so. A worktree that stays fails no release. A release the broker does not answer stops before the worktree, and keeps the claim's record for the next try. Without `remove_worktree`, the answer says the worktree stays, as before. The release deletes the claim's record, which names the worktree, so a later release cannot find it: remove it then with `git worktree remove` and `git branch -D` in the checkout.

## Waiting on a claim

`fleet_wait` takes `issues`, the claims to wait on, and `timeout` in seconds: 300 by default and 600 at most, as one MCP call can last that long. A larger timeout waits 600 s, and the answer says so. It reads this Mac's claim records every 2 s and returns when one of them gains `stopped` or is deleted, naming each claim that stopped with the reason and the ones still held. An issue it finds stopped or without a record at its start answers at once. It runs beside the other tools, so a `fleet_status` or `fleet_release` call is answered while it waits.

## Pre-flights

`fleet_preflight` has the broker run the checkout's pre-flight of a claim's branch on a machine of its own, not on your Mac. It works in a session started in a claim's worktree, the directory the MCP server runs in, and only while HEAD there is on the claim's branch. Anywhere else, on another branch or on a detached HEAD, it refuses and sends nothing.

Without `sha` it sends a bundle of the branch, made as a push makes one ("Tokens and git" below), to the broker's `POST /v1/donor/claims/<issue>/preflight`, with the claim's base branch as `base`. The run checks the branch's tip, a commit: uncommitted changes do not go along, and the branch need not be pushed. The broker starts a run, or answers with the run of that commit that goes on, or with the pass it holds of that commit on that base. A claim runs one pre-flight at a time, so while another of its runs goes on the broker refuses the start, and the answer names that run's commit. A broker without a free machine refuses it too, and the answer gives its reason. The start goes once.

Then the tool reads `GET /v1/donor/claims/<issue>/preflight/<sha>` every 25 s until the run ends or `timeout` passes: 300 s by default and 600 s at most, as with `fleet_wait`. A read the broker does not answer, or answers with 502 to 504, is tried again at the next one. A run may take 90 minutes. An answer that says the run goes on names its commit, and `fleet_preflight` with that `sha` reads the run again and waits again without starting one.

The answer names the commit and the base branch, and:

- on a pass, when the run ended and the pass record's line, which names the lanes and their times;
- on a failure, or a run that ended in an error, when it ended and the run's log, its last 50 lines at most, which the broker keeps with the run's record, and how to read them again;
- on a run that goes on, when it started and how to read it again.

It leaves out the machine the run ran on. The broker keeps one record per commit, so a later start of the same commit on another base replaces the run: the answer says so, and to start again. A failure, an error, a replaced run and a refusal are error results; a pass and a run that goes on are not. It runs beside the other tools, as `fleet_wait` does.

## Tokens and git

The broker mints every token; the MCP server keeps them in memory and hands them out over a socket only you can open. Nothing is written to disk.

- `git-credential-pepfleet` gives git a read-only token for github.com, for clones and fetches. `fleet_setup` sets it and the LFS URL in a checkout cloned over HTTPS, the one it clones included. A checkout you cloned over SSH keeps your own GitHub credentials for git and LFS; its task worktrees push through the broker all the same.
- `git-remote-pepfleet` pushes: a task worktree's push URL is `pepfleet::<issue>`, so `git push origin <branch>`, or `git push origin HEAD` on the branch, sends a bundle of the branch to the broker, which pushes it. `--force-with-lease` forces. The broker pushes the claim's branch and no tag, so the worktree turns `push.followTags` off. A refused push says the broker's reason, a bundle over its size limit included. When the pushed commits add Git LFS pointers, the LFS objects the worktree holds go along with the bundle, and the broker uploads the ones GitHub lacks before it pushes.
- `git-lfs-pepfleet` is the LFS transfer agent of a task worktree's `lfs.pushurl`: it answers git-lfs's pre-push uploads as done without sending anything, since `git-remote-pepfleet` carries the objects, and stops a push to any remote but `origin`, which would arrive without them. Downloads keep the checkout's endpoint: `lfs.url` and the read-only token, or in a checkout cloned over SSH your own GitHub credentials.
- `shims/gh` runs gh with the claim's token in a claim's worktree, so the PR and issue calls act as the fleet App and never with your saved gh login. A claim's worktree is the one at the path the claim was taken with, or, wherever `git worktree move` put it, a worktree whose origin push URL is `pepfleet::<issue>`, as long as the claim's record is on this machine. Without the token it exits 1 and gh does not run, as it does where git cannot read the directory's config while you hold a claim. A `GH_TOKEN` you set, any directory outside a claim's worktree or outside git, and the worktree of a claim `fleet_release` released get gh unchanged.
- `pep-fleet-token github [--issue <n>]` and `pep-fleet-token ado` print a token, for `GH_TOKEN` and the like.

Each of them needs a running Claude Code session with the plugin, which runs the MCP server. Claude Code puts the plugin's `bin/` on PATH after your own directories, so the shims come in through the SessionStart hook instead; in a terminal of your own, put `shims/` ahead of PATH yourself.

## DeployMate tasks

A task that tests against a PEP environment runs the checkout's `deploymate` CLI in broker mode: the broker creates, lists and deletes the envs of your claim, DeployMate VMs on the tailnet, and the CLI reaches them over the tailnet with the claim's SSH key. The broker hands you such a task as the next one only when `fleet_health` offers `deploymate`; an issue you name is claimed whatever it needs, so run `fleet_health` first.

The toolchain hook exports four variables in a session that starts in a claim's worktree, and nowhere else, the checkout included:

| Variable                | What it holds                                                                                       |
| :---------------------- | :-------------------------------------------------------------------------------------------------- |
| `DEPLOYMATE_BROKER_URL` | the broker's address, from `PEP_FLEET_BROKER` or the last search; it turns the CLI's broker mode on |
| `DEPLOYMATE_ISSUE`      | the claim's issue, which `create` and `release` act for                                             |
| `DEPLOYMATE_SSH_KEY`    | the claim's private SSH key, `keys/<issue>` in the state directory; `create` sends its `.pub` half  |
| `DEPLOYMATE_SESSION`    | the claim's session id                                                                              |

One it cannot set, as when no broker answers the search, is a line on stderr, and the session starts with the others.

- `shims/deploymate` runs the tree's `_fleet/deploymate/deploymate`, and `shims/fleet-secret` its `_fleet/openbao/fleet-secret`, which in broker mode runs `fleet-secret run deploymate -- <command>` as the command alone. The tree is the git top level of the working directory when it holds that file and is the checkout or one of its worktrees, a claim's among them, else the worktree of the claim `DEPLOYMATE_ISSUE` names: another repository's file of that name never runs. Anywhere else the shim exits 1 with the reason. Arguments, stdin, the environment and the exit code pass through unchanged.

What the Mac needs for DeployMate tasks:

- the broker's env routes: `fleet_health`'s `envs` line passes when the broker answers `GET /v1/donor/envs`, and fails with its reason, a broker that runs no DeployMate envs included;
- tailnet reach to the env VMs: the `env reach` line passes when an online peer tagged `tag:deploymate` answers on port 22 (ssh) and 1521 (Oracle), fails when none of the peers it tried answers on both, and passes, saying so, while no env VM is online;
- `ssh`, for `deploymate ssh` and `deploy`, and Python 3.9 or newer for the CLI;
- a public IPv4 address the CLI can look up: `create` and `allow` send it, and the env lets it reach its web PEP and Keycloak;
- for `deploy`, the checkout's toolchain with Java, zsh, jq, and the Oracle JDBC driver (`ojdbc17`) in `~/.m2`;
- the reference repos, below.

## Reference repos

Tasks read the legacy code in `p2` and the deployment config in `ansible`. When you have a checkout of one already, give its path to `fleet_setup`, which then uses it and clones nothing for that repo. Ask Claude Code to run `fleet_setup` with `references` set to, for instance:

```json
{ "p2": "~/src/p2", "ansible": "~/src/ansible" }
```

Each path is the top level of a git working tree, a linked worktree included, whose `origin` is the repo's URL in the table under `## Clone URLs` of the checkout's `_docs/10 Knowledge/Architecture/Reference Repos.md`. An Azure DevOps URL matches in its HTTPS and SSH forms and in the older `visualstudio.com` ones. `fleet_setup` checks the path with `git rev-parse` and `git remote get-url origin`, and records it in its state. It never fetches, repacks or changes such a checkout. A path that is no git checkout, or a clone of another repo, is its line with the reason, and that repo is neither recorded nor cloned in that run. Any repo with a row in that table can be given, `pp-services` for one. Paths given later add to the recorded ones, and `""` forgets one. Each later `fleet_setup` checks the recorded paths again and says when one is no longer the repo's checkout.

For `p2` and `ansible` with no checkout of yours recorded, `fleet_setup` clones each one that is missing into `~/repos/<name>` with `git clone --filter=blob:none`, from the URL in that table. The plugin names no URL and adds no credential helper to these clones: git signs in with your own Azure DevOps login, as your own git credentials hold it, and asks nothing on the terminal. A clone that fails, or a checkout that names no URL, is its line, and setup goes on.

A session that starts in a claim's worktree gets `REFERENCE_REPO_<NAME>` set to each recorded path, `<NAME>` being the repo's name upper-cased with `-` as `_`: `REFERENCE_REPO_P2`, `REFERENCE_REPO_PP_SERVICES`. The checkout's own tools read the repo there instead of in `~/repos/`. A recorded path that is no git checkout any more is left out, with a line on stderr, so those tools fall back to `~/repos/`. No other directory gets these variables, the checkout included.

`fleet_health` looks for each repo at its recorded path first, then in `~/repos/`, and names where it found it. It warns while `p2` or `ansible` is in neither place, or a recorded path is no git checkout any more; a task that needs a missing repo hands back at the step that needs it.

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

`${XDG_STATE_HOME:-~/.local/state}/pep-fleet/`, readable by you only: the broker's address, the checkout, the paths of your own reference checkouts that `fleet_setup` recorded, your claims, their SSH keys, the server sockets, and each claim's window with the state of its usage report and the report sent first (`usage.json`), which outlives the claim's release. `PEP_FLEET_BROKER` names the broker instead of searching the tailnet for it. Every request to the broker, the search's included, carries the header `X-Fleet-Donor: 1`. The broker refuses a donor request without it, and a web page open on this Mac cannot send it.

A 502, 503 or 504 answer is asked again up to three times, four attempts in all, after waits of 1, 2 and 4 s. This covers every GET to the broker except the search's probe and the env list, whose 503 says the broker runs no DeployMate envs; the claim and the releases of `fleet_take_task` and `fleet_release`; and `fleet_take_task`'s read of the issue's title from GitHub. No 4xx is asked again, and a push, a pre-flight's start, a token, a renewal or a usage report goes once. A claim asked again that the broker answers as a renewal counts as one, as the first attempt may have made it or a session elsewhere may hold it: a failure after it keeps the claim.

## Tests

Python 3.9 or newer, standard library only:

```
cd skills/pep-fleet && python3 -m unittest
```
