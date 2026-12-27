"""The MCP tools: fleet_setup, fleet_health, fleet_take_task, fleet_status, fleet_wait, fleet_preflight and
fleet_release.

Each tool returns its text and whether it failed. The rules with substance (who may take which task, how a task
runs) live in the broker and in the checkout's own skills; these tools only set the machine up and hand over.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import time
import unicodedata
import urllib.parse
import uuid
from http.client import HTTPException
from pathlib import Path

import pepfleet
import usage
from pepfleet import BrokerError, FleetError, failure, run

HOMEBREW_INSTALL = '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
BREW_PATHS = ("/opt/homebrew/bin/brew", "/usr/local/bin/brew")
TAILSCALE_CASK = "tailscale-app"
INSTALL_SECONDS = 1800
CLONE_SECONDS = 3600
GIT_SECONDS = 900
# Above the broker's own bound on a claim, its reads of GitHub and then five minutes of claim.py, which it finishes
# even when the donor hangs up.
CLAIM_SECONDS = 360
# Below this much free disk on the home volume, in GB of 10**9 bytes, the disk line fails, as on a fleet host.
DISK_FLOOR_GB = 50
GB = 10 ** 9
VERSION = re.compile(r"(\d+(?:\.\d+)+)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")
PINNED = ("claude", "codex")
PIN_FILE = "_fleet/versions.json"
# How long a Claude Code or Codex older than the checkout's pin warns after the pin rose above it, before the versions
# line fails: an update replaces the binary that running task sessions use, so the developer updates between tasks.
PIN_GRACE_SECONDS = 48 * 3600
# The whole line of `<name> --version` that gives the tool's own version. A launcher may print other lines, with other
# programs' versions, around it.
VERSION_LINES = {"claude": re.compile(rf"^({VERSION.pattern}) \(Claude Code\)$", re.MULTILINE),
                 "codex": re.compile(rf"^codex-cli ({VERSION.pattern})$", re.MULTILINE)}
SLUG_LENGTH = 40
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# The fleet dispatcher's prompt: with the claim's session, the task skill takes the broker's claim as its own.
PROMPT = "Run task #{issue} with the `task` skill. Your claim session id is {session}."
# The tag of the env VMs on the tailnet, and the ports a task reaches them on: ssh and Oracle.
ENV_TAG = "tag:deploymate"
ENV_PORTS = (22, 1521)
REACH_SECONDS = 3  # the connect timeout of each port
REACH_PEERS = 4  # the env VMs tried at most
# The broker lists the donor's envs with one status call of up to a minute each, and a donor holds two at most.
ENVS_SECONDS = 150
# The reference checkouts a task may read, cloned beside the checkout unless the donor names their own; the
# checkout's note names their URLs.
REFERENCE_REPOS = ("p2", "ansible")
REFERENCE_NOTE = Path("_docs", "10 Knowledge", "Architecture", "Reference Repos.md")
REFERENCE_ROW = re.compile(r"\|\s*`([^`|]+)`\s*\|\s*(\S+)\s*\|")
# The donor's own checkouts are only read: no git call on them takes the index lock to refresh it.
READ_ONLY = {"GIT_OPTIONAL_LOCKS": "0"}
FORGET = 'give fleet_setup its path in references again, or "" to forget it'
# Azure DevOps names a repository by organisation, project and name, over HTTPS and SSH and on its old
# visualstudio.com hosts, which older clones still carry. A URL without the project names the project of the
# repository's own name.
_ADO_SSH_HOST = r"(?:ssh\.dev\.azure\.com|vs-ssh\.visualstudio\.com)"
ADO_URLS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    r"https?://(?:[^@/]*@)?dev\.azure\.com/(?P<org>[^/]+)/(?:(?P<project>[^/]+)/)?_git/(?P<repo>[^/]+)",
    r"https?://(?:[^@/]*@)?(?P<org>[^./@]+)\.visualstudio\.com/(?:DefaultCollection/)?(?:(?P<project>[^/]+)/)?_git/"
    r"(?P<repo>[^/]+)",
    rf"(?:ssh://[^@/]+@{_ADO_SSH_HOST}(?::\d+)?/|[^@/:]+@{_ADO_SSH_HOST}:)v3/(?P<org>[^/]+)/(?P<project>[^/]+)/"
    r"(?P<repo>[^/]+)",
))
PASS, FAIL, WARN = "PASS", "FAIL", "WARN"
# Claude Code's list of the plugins it installed, in its plugins root: under "plugins", each "<name>@<marketplace>"
# names a list of installs, each with its installPath and version.
INSTALLED_PLUGINS = "installed_plugins.json"
# The worktree's package workspace, whose node_modules a take prepares, and how long its clone or install may take.
WEBAPPS = "webapps"
NODE_MODULES_SECONDS = 900
# macOS's own cp, for its -c (clonefile): a GNU cp ahead on PATH reads -c as --preserve=context.
MACOS_CP = "/bin/cp"
# fleet_wait's wait when the call names none, the longest it waits, and how often it reads the claim records. Calls
# of this order are known to last: fleet_release holds one for pepfleet.RELEASE_SECONDS.
WAIT_SECONDS = 300
WAIT_CAP = 600
WAIT_POLL = 2
# fleet_preflight waits as fleet_wait does, as a run may take 90 minutes. The broker's start reads GitHub and picks
# the machine before it answers.
PREFLIGHT_START_SECONDS = 300
PREFLIGHT_READ_SECONDS = 30
PREFLIGHT_POLL = 25
# The lines of a failed run's log the answer shows. The broker keeps 200 of up to 1000 bytes, which can pass the 25,000
# tokens Claude Code takes of a tool's answer by default (MAX_MCP_OUTPUT_TOKENS).
PREFLIGHT_TAIL = 50
# A commit id in a refusal's text, which names the claim's run that goes on.
COMMIT_IN_TEXT = re.compile(rf"\b(?:{pepfleet.SHA.pattern})\b")

_NONE = {"type": "object", "properties": {}, "additionalProperties": False}
TOOLS = [
    {"name": "fleet_setup",
     "description": "Set this Mac up to take PEP fleet tasks: Homebrew, Tailscale, a Docker engine, gh, git-lfs, "
                    "the vinculum checkout, mise, and the reference repos p2 and ansible: your own checkouts where "
                    "references names them, else clones in ~/repos made with your own git login. Checks each first "
                    "and installs only what is missing; one line per step.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "checkout": {"type": "string",
                      "description": "Where the vinculum checkout is or goes; default PEP_FLEET_CHECKOUT, else "
                                     "~/repos/vinculum."},
         "references": {"type": "object", "additionalProperties": {"type": "string"},
                        "description": "Your own checkouts of reference repos by repo name, as {\"p2\": \"~/src/p2\", "
                                       "\"ansible\": \"~/src/ansible\"}: each the top level of a git checkout whose "
                                       "origin is the repo's clone URL in the vinculum checkout's Reference Repos "
                                       "note. Setup records them, clones nothing for them and never changes them; a "
                                       "claim's sessions get each as REFERENCE_REPO_<NAME>. \"\" forgets a recorded "
                                       "one; paths given before stay recorded."}}}},
    {"name": "fleet_health",
     "description": "Check this machine: tailnet login, broker, tool versions, the checkout's mise toolchain, "
                    "Docker, the broker's env routes, reach to the env VMs, free disk, checkout, read token, "
                    "reference repos (your own checkouts setup recorded, else ~/repos), and whether Claude Code has "
                    "installed a newer pep-fleet than this server runs. One PASS, FAIL or WARN line per check, then "
                    "the capabilities it offers: docker, and deploymate once the env routes and the reach pass.",
     "inputSchema": _NONE},
    {"name": "fleet_take_task",
     "description": "Claim a fleet task through the broker and make its worktree with its mise toolchain installed "
                    "and its webapps/node_modules prepared: the next free one for the capabilities fleet_health "
                    "lists, a named issue, or the next free one under a feature.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "issue": {"type": "integer", "minimum": 1, "description": "The issue to take."},
         "feature": {"type": "integer", "minimum": 1,
                     "description": "A feature issue: take the next free task under it."}}}},
    {"name": "fleet_status",
     "description": "Who the broker sees, where it is, the claims this machine holds with their worktree and SSH "
                    "key, and the usage reports still to send.",
     "inputSchema": _NONE},
    {"name": "fleet_wait",
     "description": "Wait until one of the named claims this machine holds stops: its record gains stopped, as "
                    "after the task skill's claim.py release or a renewal the broker refused, or its record goes, as "
                    "after fleet_release. Answers which claims stopped and why, or that none did within the timeout. "
                    "A named issue this machine holds no claim on answers at once.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["issues"], "properties": {
         "issues": {"type": "array", "minItems": 1, "items": {"type": "integer", "minimum": 1},
                    "description": "The claimed issues to wait on, as [7, 9]."},
         "timeout": {"type": "integer", "minimum": 1,
                     "description": f"Seconds to wait at most: {WAIT_SECONDS} by default, {WAIT_CAP} at most."}}}},
    {"name": "fleet_preflight",
     "description": "In a session started in a claim's worktree, with HEAD on the claim's branch or on tooling/<n>: "
                    "send the branch to the broker, which runs the checkout's pre-flight of its tip on the claim's "
                    "base branch on a machine of its own, and wait for the run's end; with sha, read the run of that "
                    "commit again instead. Answers the commit and the base, and passed with the pass record's line, "
                    "failed or error with the last lines of the run's log, or still running with how to read it "
                    "again. A tip without _ci/preflight.sh, as an orphan tooling/<n>'s, needs no pass, and nothing is "
                    "sent. The run checks the commit, not the working tree.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "sha": {"type": "string", "pattern": f"^({pepfleet.SHA.pattern})$",
                 "description": "The full id of a commit whose run to read again instead of starting one, as the "
                                "answer names it."},
         "timeout": {"type": "integer", "minimum": 1,
                     "description": f"Seconds to wait for the run's end at most: {WAIT_SECONDS} by default, "
                                    f"{WAIT_CAP} at most. A run may take 90 minutes."}}}},
    {"name": "fleet_release",
     "description": "Release a claim: the broker drops it and says who goes on with the issue, its SSH key pair "
                    "and local record go, and the Claude usage of the sessions that began in its worktree goes to the "
                    "broker. The worktree stays unless remove_worktree is true and it is clean and pushed.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["issue"], "properties": {
         "issue": {"type": "integer", "minimum": 1, "description": "The claimed issue."},
         "remove_worktree": {"type": "boolean",
                             "description": "Also remove the claim's worktree with git worktree remove, and its "
                                            "local branch, when git status lists nothing in it, it is on the "
                                            "claim's branch and every commit of its HEAD is on a branch of origin; "
                                            "otherwise the answer says why it stays."}}}},
]
NAMES = {tool["name"] for tool in TOOLS}


def _number(arguments: dict, key: str, required: bool = False) -> int | None:
    value = arguments.get(key)
    if value is None and not required:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FleetError(f"{key} is an issue number")
    return value


def _issues(arguments: dict) -> list:
    """The issue numbers of fleet_wait's issues, each once, in their order."""
    value = arguments.get("issues")
    if not isinstance(value, list) or not value or \
            any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in value):
        raise FleetError("issues is a list of issue numbers, as [7, 9]")
    return list(dict.fromkeys(value))


def _seconds(arguments: dict, key: str) -> int | None:
    value = arguments.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FleetError(f"{key} is a whole number of seconds, 1 or more")
    return value


def _commit(arguments: dict, key: str) -> str | None:
    value = arguments.get(key)
    if value is not None and not (isinstance(value, str) and pepfleet.SHA.fullmatch(value)):
        raise FleetError(f"{key} is a full commit id, 40 or 64 lower-case hex digits, as fleet_preflight's answer "
                         "names it")
    return value


def _bounded(timeout: int | None) -> tuple:
    """(seconds, lines) of a wait asked for timeout seconds: the default without one, at most the cap, and the line
    that says so when the cap cuts it."""
    asked = WAIT_SECONDS if timeout is None else timeout
    seconds = min(asked, WAIT_CAP)
    lines = [f"timeout: {asked} s is above the cap of {WAIT_CAP} s, so the wait lasted {WAIT_CAP} s at most"] \
        if asked > WAIT_CAP else []
    return seconds, lines


def _flag(arguments: dict, key: str) -> bool:
    value = arguments.get(key)
    if value is not None and not isinstance(value, bool):
        raise FleetError(f"{key} is true or false")
    return bool(value)


def slug(title: str) -> str:
    """A branch slug from an issue title, as the fleet's dispatcher makes it: ASCII, lower case, words joined by
    dashes, at most SLUG_LENGTH characters."""
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower())
    text = ""
    for word in words:
        if text and len(text) + 1 + len(word) > SLUG_LENGTH:
            break
        text = f"{text}-{word}" if text else word[:SLUG_LENGTH]
    return text or "task"


def plan_worktree(checkout: Path, issue: int, title: str, base: str) -> tuple:
    """(branch, start, worktree) as the fleet's dispatcher plans them: a branch an earlier attempt pushed wins, the
    one named after the title, else the newest; otherwise the title's branch starts from origin/<base>. A branch
    origin/<base> already contains is merged work, not an earlier attempt. An empty title, as any title without a
    word, names the branch <issue>-task."""
    prefix = f"{issue}-"
    own = prefix + slug(title)
    listed = git(checkout, "for-each-ref", "--sort=-committerdate", "--format=%(refname:lstrip=3)",
                 f"--no-merged=origin/{base}", f"refs/remotes/origin/{prefix}*")
    pushed = listed.stdout.split()
    if own in pushed:
        branch, start = own, f"origin/{own}"
    elif pushed:
        branch, start = pushed[0], f"origin/{pushed[0]}"
    else:
        branch, start = own, f"origin/{base}"
    directory = re.sub(r"[^A-Za-z0-9._-]+", "-", branch[len(prefix):])
    return branch, start, checkout.parent / f"work-{issue}-{directory}"


def is_uuid(text) -> bool:
    try:
        uuid.UUID(text)
    except (TypeError, ValueError, AttributeError):
        return False
    return True


def file_at(path: Path) -> tuple | None:
    """Which file is at path, by its inode and mtime; None for none."""
    try:
        found = path.stat()
    except FileNotFoundError:
        return None
    return found.st_ino, found.st_mtime_ns


def a(noun) -> str:
    """The noun with its indefinite article: a lender, an operator."""
    return f"{'an' if str(noun)[:1].lower() in 'aeiou' else 'a'} {noun}"


def brew_bins() -> tuple:
    """Homebrew's bin directories on this machine, for a server whose PATH lacks them."""
    return tuple(os.path.dirname(path) for path in BREW_PATHS if os.path.isdir(os.path.dirname(path)))


def git(directory: Path, *args: str, timeout: float = GIT_SECONDS, check: bool = True, extra_env=None):
    """git in directory, with git-lfs found where Homebrew put it."""
    result = run(["git", "-C", str(directory), *args], timeout=timeout, extra_path=brew_bins(), extra_env=extra_env)
    if check and result.returncode:
        raise FleetError(failure(result))
    return result


def git_fatal(result) -> str | None:
    """git's reason for a failure: its first fatal line, as the lines after it are advice."""
    return next((line.strip() for line in result.stderr.splitlines() if line.startswith("fatal:")), None)


def git_reason(result) -> str:
    """Why a git command failed, in one line: its fatal line, else its last line."""
    return git_fatal(result) or failure(result)


def branch_of(directory: Path) -> str:
    """The branch checked out in directory, "" for a detached HEAD."""
    return git(directory, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()


def kept_worktree(record: dict | None) -> tuple | None:
    """(branch, worktree) of a claim's record while the worktree is on that branch, else None."""
    branch, worktree = (record or {}).get("branch"), (record or {}).get("worktree")
    if not (isinstance(branch, str) and branch and isinstance(worktree, str) and os.path.isdir(worktree)):
        return None
    return (branch, Path(worktree)) if branch_of(Path(worktree)) == branch else None


def same_window(record: dict | None, answer: dict) -> bool:
    """Whether this machine's claim record is of the window a claim answer names: the same claimed_at, or any record
    where the record or the answer has none. A record of a window that lapsed is not of the one another machine
    opened next."""
    if record is None:
        return False
    mine, answered = usage.started_at(record), usage.started_at(answer)
    return mine is None or answered is None or mine == answered


def opened_here(record: dict | None) -> bool:
    """Whether a take on this machine opened the window its claim record names, as that take noted: False for a
    record of a take that renewed a claim, of an older plugin, or whose claimed_at the renew hook moved since."""
    return isinstance(record, dict) and "opened" in record and record["opened"] == record.get("claimed_at")


def claimed_from(answer: dict) -> str | None:
    """The machine a claim answer says its window was opened from; None for a broker that names none."""
    machine = answer.get("claimed_from")
    return machine if isinstance(machine, str) and machine else None


def claimed_here(answer: dict) -> bool:
    """Whether the machine a claim answer says its window was opened from is this one, as tailscale status names it.
    False where the answer names none or tailscale status cannot tell, which fails no take."""
    machine = claimed_from(answer)
    if machine is None:
        return False
    try:
        return pepfleet.machine_label(pepfleet.tailscale_status()) == machine.lower()
    except FleetError:
        return False


def claim_head(issue: int, answer: dict, renewed: bool) -> str:
    """A take's first line, before the title. A renewed claim's says since when this login holds it and from which
    machine."""
    if not renewed:
        return f"claimed #{issue}"
    return (f"already claimed #{issue} by this login since {usage.started_at(answer) or 'a time not known'}, from "
            f"{claimed_from(answer) or 'a machine not known'}")


def other_session(answer: dict, this_machine: bool) -> str:
    """The session besides this take's that may be at work on a renewed claim: another on this machine where
    this_machine says the answer names it, else one on the machine the answer names."""
    if this_machine:
        return "another session on this machine"
    return f"a session on {claimed_from(answer) or 'another machine'}"


def renewal_line(issue: int, answer: dict, record: dict | None, first: int | None, this_machine: bool) -> str:
    """The line on who took the claim a take renewed: a take on this machine, whose record of the window is record,
    and unless that take opened the window, another session too; else, where the broker answered the first attempt
    with the status first, that attempt or another session, which the take cannot tell apart; else another session.
    That other session is on this machine where this_machine says the answer names it, else on another machine."""
    if record is not None:
        taken = record.get("taken_at")
        worktree = record.get("worktree")
        return (f"claim: a session on this machine took #{issue} before" +
                (f", at {taken}" if isinstance(taken, str) else "") +
                (f", with the worktree {worktree}" if isinstance(worktree, str) else "") +
                ("" if opened_here(record) else
                 (", and the claim is this machine's" if this_machine else "") +
                 f", but this machine has no note that it opened the claim, so {other_session(answer, this_machine)} "
                 f"may be at work on #{issue}; a fleet_release here ends that session's claim too"))
    if first is not None and this_machine:
        return (f"claim: the broker answered HTTP {first} first and then had #{issue} as this machine's claim: the "
                "first attempt may have made it, or another session on this machine holds it, and this take cannot "
                "tell which; a fleet_release here ends such a session's claim too")
    if first is not None:
        return (f"claim: the broker answered HTTP {first} first and then had #{issue} as yours: the first attempt may "
                "have made the claim, or a session on another machine holds it, and this take cannot tell which; a "
                "fleet_release here ends such a session's claim too")
    if this_machine:
        return (f"claim: #{issue} is this machine's claim, but this machine holds no record of it: another session "
                "here took it, an earlier take here took it and then failed, or its record was lost; another session "
                f"on this machine may be at work on #{issue}, and a fleet_release here ends that session's claim too")
    return (f"claim: this machine holds no record of it, so a session on {claimed_from(answer) or 'another machine'} "
            f"may be at work on #{issue}; a fleet_release here ends that session's claim too")


def tracked_changes(directory: Path):
    """git status of the tracked files, without taking the index lock."""
    return git(directory, "--no-optional-locks", "status", "--porcelain", "--untracked-files=no", check=False)


class Fleet:
    """The tools of one MCP server. store holds its tokens; platform is sys.platform, replaceable for tests."""

    def __init__(self, store, platform: str | None = None):
        self.store = store
        self.platform = platform or sys.platform

    def call(self, name: str, arguments: dict) -> tuple:
        try:
            if name == "fleet_setup":
                checkout = arguments.get("checkout")
                if checkout is not None and not (isinstance(checkout, str) and checkout.strip()):
                    raise FleetError("checkout is a path")
                references = arguments.get("references")
                if references is not None and not (isinstance(references, dict) and all(
                        isinstance(name, str) and isinstance(path, str) for name, path in references.items())):
                    raise FleetError('references maps repo names to checkout paths, as {"p2": "~/src/p2"}')
                return self.setup(checkout, references)
            if name == "fleet_health":
                return self.health()
            if name == "fleet_take_task":
                return self.take_task(_number(arguments, "issue"), _number(arguments, "feature"))
            if name == "fleet_status":
                return self.status()
            if name == "fleet_wait":
                return self.wait(_issues(arguments), _seconds(arguments, "timeout"))
            if name == "fleet_preflight":
                return self.preflight(_commit(arguments, "sha"), _seconds(arguments, "timeout"))
            if name == "fleet_release":
                return self.release(_number(arguments, "issue", required=True), _flag(arguments, "remove_worktree"))
        except FleetError as error:
            return str(error), True
        return f"unknown tool: {name}", True

    # --- fleet_setup -------------------------------------------------------------------------------------------

    def setup(self, checkout: str | None = None, references: dict | None = None) -> tuple:
        if self.platform != "darwin":
            return (f"fleet_setup supports macOS only, and this machine runs {self.platform}. Install Tailscale, a "
                    "Docker engine, gh, git-lfs and mise yourself, then run fleet_health."), True
        lines = []
        failed = False

        def say(step: str, text: str, bad: bool = False):
            nonlocal failed
            lines.append(f"{step}: {text}")
            failed = failed or bad

        brew = pepfleet.which("brew") or next((path for path in BREW_PATHS if os.access(path, os.X_OK)), None)
        if brew is None:
            say("homebrew", "missing. Install it in your terminal, where its installer asks your password once:\n"
                f"    {HOMEBREW_INSTALL}\nthen run fleet_setup again.", True)
            return "\n".join(lines), failed
        say("homebrew", f"present at {brew}")
        extra = (os.path.dirname(brew),)

        if not self._tailscale(brew, extra, say):
            return "\n".join(lines), True
        self._docker(brew, extra, say)
        for name in ("gh", "git-lfs"):
            self._formula(brew, extra, name, say)
        target = pepfleet.checkout_path(checkout)
        cloned = self._checkout(target, extra, say)
        if cloned:
            pepfleet.save_config(checkout=str(target))
        mise = self._formula(brew, extra, "mise", say)
        if mise and cloned:
            why = mise_install(mise, target, CLONE_SECONDS, extra)
            if why:
                say("mise install", f"failed: {why}", True)
            else:
                say("mise install", f"done in {target}")
        elif mise:
            say("mise install", "skipped: no checkout", True)
        self._reference_repos(target if cloned else None, extra, say, references or {})
        if not failed:
            lines.append("Next: fleet_health.")
        return "\n".join(lines), failed

    def _tailscale(self, brew: str, extra: tuple, say) -> bool:
        """Tailscale installed, running and logged in; False stops the setup."""
        if pepfleet.tailscale_cli(extra) is None:
            result = run([brew, "install", "--cask", TAILSCALE_CASK], timeout=INSTALL_SECONDS, extra_path=extra)
            if result.returncode:
                say("tailscale", f"failed: {failure(result)}. Install it in your terminal with "
                    f"`brew install --cask {TAILSCALE_CASK}`, then run fleet_setup again.", True)
            else:
                say("tailscale", "installed. Open Tailscale, log in with your company login, then run fleet_setup "
                    "again.", True)
            return False
        try:
            status = pepfleet.tailscale_status(extra)
        except FleetError as error:
            say("tailscale", f"failed: {error}", True)
            return False
        backend, login = status.get("BackendState"), pepfleet.tailnet_login(status)
        if backend != "Running" or not login:
            say("tailscale", f"present but not connected ({backend or 'no state'}). Open Tailscale, log in with "
                "your company login, then run fleet_setup again.", True)
            return False
        say("tailscale", f"present, logged in as {login}")
        return True

    def _docker(self, brew: str, extra: tuple, say) -> None:
        if docker_answers(extra):
            say("docker", "present: docker info answers")
            return
        missing = [name for name in ("colima", "docker") if not pepfleet.which(name, extra)]
        if missing:
            result = run([brew, "install", *missing], timeout=INSTALL_SECONDS, extra_path=extra)
            if result.returncode:
                say("docker", f"failed: {failure(result)}", True)
                return
        result = run(["colima", "start"], timeout=INSTALL_SECONDS, extra_path=extra)
        if result.returncode:
            say("docker", f"failed: {failure(result)}", True)
        elif not docker_answers(extra):
            say("docker", "failed: colima started, but docker info does not answer", True)
        else:
            say("docker", ("installed " + " and ".join(missing) + ", " if missing else "") + "colima started")

    def _formula(self, brew: str, extra: tuple, name: str, say) -> str | None:
        """The path of a Homebrew formula's command, installed when missing."""
        found = pepfleet.which(name, extra)
        if found:
            say(name, "present")
            return found
        result = run([brew, "install", name], timeout=INSTALL_SECONDS, extra_path=extra)
        found = pepfleet.which(name, extra)
        if result.returncode or not found:
            say(name, f"failed: {failure(result)}", True)
            return None
        say(name, "installed")
        return found

    def _checkout(self, target: Path, extra: tuple, say) -> bool:
        """The vinculum checkout at target, cloned with a read token when missing, with the credential helper."""
        try:
            repository = self.store.get("github").get("repository")
        except FleetError as error:
            say("vinculum", f"failed: no read token from the broker: {error}", True)
            return False
        if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
            say("vinculum", f"failed: the broker's token names no repository: {repository!r}", True)
            return False
        url = pepfleet.repository_url(repository)
        settings = [(f"credential.{pepfleet.git_base()}.helper", ("", "pepfleet")),
                    ("lfs.url", (f"{url}/info/lfs",)),
                    (f"lfs.{url}/info/lfs.locksverify", ("false",))]
        if target.exists() and any(target.iterdir()):
            if not (target / ".git").exists():
                say("vinculum", f"failed: {target} exists and is no git checkout; name another with checkout", True)
                return False
            origin = git(target, "config", "--get", "remote.origin.url", check=False).stdout.strip()
            if not pepfleet.is_clone_of(origin, repository):
                say("vinculum", f"failed: {target} is a clone of {origin or 'nothing'}, not {url}; set its origin "
                    "to that URL or name another checkout", True)
                return False
            # A clone over SSH is the developer's own, with their own GitHub credentials for git and LFS. The read
            # token would replace them, and LFS pushes from that checkout would fail.
            own = pepfleet.GITHUB_SSH.fullmatch(origin) is not None
            changed = False
            for key, values in ([] if own else settings):
                have = git(target, "config", "--get-all", key, check=False).stdout.splitlines()
                if have != list(values):
                    git(target, "config", "--unset-all", key, check=False)
                    for value in values:
                        git(target, "config", "--add", key, value)
                    changed = True
            if not git(target, "config", "--get", "filter.lfs.process", check=False).stdout.strip():
                result = git(target, "lfs", "install", "--local", check=False)
                if result.returncode:
                    say("vinculum", f"failed: {failure(result)}", True)
                    return False
                changed = True
            # A file git-lfs lists with "-" is still its pointer, as after a pull that failed.
            listed = git(target, "lfs", "ls-files", check=False).stdout.splitlines()
            pulled = any(line.split()[1:2] == ["-"] for line in listed)
            if pulled:
                result = git(target, "lfs", "pull", timeout=CLONE_SECONDS, check=False)
                if result.returncode:
                    say("vinculum", f"present at {target}, but {failure(result)}", True)
                    return False
            say("vinculum", f"present at {target}" + (", credential helper and LFS set" if changed else "")
                + (", LFS objects pulled" if pulled else ""))
            return True
        target.parent.mkdir(parents=True, exist_ok=True)
        options = [part for key, values in settings for value in values for part in ("-c", f"{key}={value}")]
        result = run(["git", "clone", *options, url, str(target)], timeout=CLONE_SECONDS, extra_path=extra,
                     extra_env={"GIT_LFS_SKIP_SMUDGE": "1"})
        if result.returncode:
            say("vinculum", f"failed: {failure(result)}", True)
            return False
        for step in (("lfs", "install", "--local"), ("lfs", "pull")):
            result = run(["git", "-C", str(target), *step], timeout=CLONE_SECONDS, extra_path=extra)
            if result.returncode:
                say("vinculum", f"cloned into {target}, but {failure(result)}", True)
                return False
        say("vinculum", f"cloned into {target}")
        return True

    @staticmethod
    def _reference_repos(checkout: Path | None, extra: tuple, say, given: dict) -> None:
        """The reference repos: the donor's own checkouts, given or recorded before, checked against the clone URLs
        the checkout names and recorded; REFERENCE_REPOS cloned into ~/repos where neither names one. A refused path
        is neither recorded nor cloned, and a recorded one never cloned. A problem is a line and fails no setup: only
        a task that reads the repo needs it."""
        urls = reference_urls(checkout) if checkout else {}
        recorded = recorded_references()
        kept = dict(recorded)
        for name in [*REFERENCE_REPOS, *sorted((set(given) | set(recorded)) - set(REFERENCE_REPOS))]:
            path = given.get(name)
            if checkout is None:
                no_url = "no vinculum checkout to read its clone URL from"
            elif name not in urls:
                no_url = f"{checkout / REFERENCE_NOTE} names no clone URL for it"
            else:
                no_url = None
            if path:
                top, why = (None, no_url) if no_url else own_checkout(path, urls[name])
                if top:
                    kept[name] = top
                    say(name, f"uses {top}")
                else:
                    say(name, f"not recorded: {why}"
                        + (f"; the recorded {recorded[name]} stays" if name in recorded else ""))
                continue
            if path is None and name in recorded:
                if no_url:
                    say(name, f"recorded {recorded[name]}, not checked: {no_url}")
                else:
                    top, why = own_checkout(recorded[name], urls[name])
                    say(name, f"uses {top}" if top else f"recorded {recorded[name]}, but {why}: {FORGET}")
                continue
            parts = []
            if path == "":
                parts.append(f"forgot {kept.pop(name)}" if name in kept else "no checkout was recorded to forget")
            if name in REFERENCE_REPOS:
                parts.append(Fleet._in_repos(name, urls.get(name), no_url, extra))
            say(name, "; ".join(parts))
        if kept != recorded:
            # This run's changes only, onto the record as it is now: another setup may have saved one meanwhile.
            saved = recorded_references()
            for name in set(kept) | set(recorded):
                if name not in kept:
                    saved.pop(name, None)
                elif kept[name] != recorded.get(name):
                    saved[name] = kept[name]
            pepfleet.save_config(references=saved)

    @staticmethod
    def _in_repos(name: str, url: str | None, no_url: str | None, extra: tuple) -> str:
        """A reference repo in ~/repos, cloned there from url when missing; no_url says why there is no url."""
        target = reference_dir() / name
        if (target / ".git").exists():
            return f"present at {target}"
        if no_url:
            return f"not cloned: {no_url}"
        why = clone_reference(url, target, extra)
        return f"not cloned: {why}" if why else f"cloned into {target}"

    # --- fleet_health ------------------------------------------------------------------------------------------

    def health(self) -> tuple:
        rows = []  # (PASS, FAIL or WARN, name, detail); a WARN fails no health

        def add(name: str, passed: bool, detail: str) -> None:
            rows.append((PASS if passed else FAIL, name, detail))

        whoami, why = None, None
        try:
            whoami = pepfleet.request("GET", "/v1/donor/whoami")
            broker = (True, f"{pepfleet.broker_url()} knows you as {whoami.get('login')}, {a(whoami.get('kind'))}")
        except FleetError as error:
            why = str(error)
            broker = (False, why)
        add("tailnet", *self._tailnet(whoami, why))
        add("broker", *broker)
        checkout = pepfleet.checkout_path()
        rows.append(self._versions(checkout))
        add("toolchain", *self._toolchain(checkout))
        docker = docker_answers()
        add("docker", docker, "docker info answers" if docker else "docker info does not answer: start your Docker "
            "engine, or run fleet_setup")
        deploymate = deploymate_rows()
        for row in deploymate:
            add(*row)
        add("disk", *self._disk())
        add("checkout", *self._clean(checkout))
        try:
            token = self.store.get("github")
            add("token", True, f"a read token for {token.get('repository')} mints")
        except FleetError as error:
            add("token", False, str(error))
        rows.append(self._references())
        newer = newer_plugin()
        if newer:
            rows.append((WARN, "plugin", newer))
        lines = [f"{state} {name}: {detail}" for state, name, detail in rows]
        lines.append("capabilities: " + (", ".join(capabilities(docker, deploymate)) or "none"))
        return "\n".join(lines), any(state == FAIL for state, _, _ in rows)

    def _tailnet(self, whoami: dict | None, why: str | None) -> tuple:
        try:
            status = pepfleet.tailscale_status()
        except FleetError as error:
            return False, str(error)
        backend, login = status.get("BackendState"), pepfleet.tailnet_login(status)
        if backend != "Running":
            return False, f"Tailscale is {backend or 'not running'}: open it and log in with your company login"
        if not login:
            return False, "Tailscale runs without a login: log in with your company login"
        if whoami is None:
            return False, f"logged in as {login}, which the broker did not confirm: {why}"
        if str(whoami.get("login", "")).lower() != login.lower():
            return False, f"logged in as {login}, but the broker sees {whoami.get('login')}"
        return True, f"running, logged in as {login}"

    @staticmethod
    def _versions(checkout: Path) -> tuple:
        """The versions row: Claude Code and Codex against the checkout's pin. One newer than its pin passes with a
        note, as a developer's own tools update ahead of the pin. One older than its pin warns while the pin has
        stood above it for less than PIN_GRACE_SECONDS, and fails from then on."""
        pins = pepfleet.read_json(checkout / PIN_FILE)
        if not isinstance(pins, dict):
            return FAIL, "versions", f"no {PIN_FILE} in {checkout}: run fleet_setup"
        newer, at_pin, behind, problems, notes = [], [], [], [], []
        for name in PINNED:
            pinned = pinned_version(pins, name)
            version = tool_version(name)
            numbers, pinned_numbers = version_numbers(version), version_numbers(pinned)
            if version is None and name == "codex":
                notes.append("no codex, so a task's Codex review goes back to the fleet")
            elif numbers and pinned_numbers and numbers > pinned_numbers:
                newer.append(f"{name} {version} (newer than the pinned {pinned})")
            elif numbers and version == pinned:
                at_pin.append(f"{name} {version}")
            elif numbers and pinned_numbers and numbers < pinned_numbers:
                state, part = behind_pin(checkout, name, version, pinned)
                (behind if state == WARN else problems).append(part)
            else:
                problems.append(f"{name} {version or 'missing'} (pinned {pinned})")
        if problems:
            return FAIL, "versions", "; ".join(problems + behind + newer + notes)
        if behind:
            return WARN, "versions", "; ".join(behind + newer + notes)
        versions = newer + ([", ".join(at_pin) + " as pinned"] if at_pin else [])
        return PASS, "versions", "; ".join([", ".join(versions), *notes])

    @staticmethod
    def _toolchain(checkout: Path) -> tuple:
        """The tools the checkout pins for mise, each installed and active at its pin. The pins are the rows of
        `mise ls --current` that a config file in the checkout's root requests, found by path rather than by a scope
        flag: older mise lacks --no-global, and mise 2027.7 removes its old name --local. A MISE_<TOOL>_VERSION
        variable replaces a config file's request, so the pins come from a listing without those variables, and a
        pin one of them replaces fails. mise, not this check, maps a variable to its tool: MISE_NODEJS_VERSION sets
        node."""
        mise = mise_cli()
        if mise is None:
            return False, "mise is not installed: run fleet_setup"
        if not (checkout / ".git").exists():
            return False, f"no checkout at {checkout}: run fleet_setup"
        current, why = mise_current(mise, checkout)
        if why:
            return False, why
        variables = {name: None for name in os.environ if name.startswith("MISE_") and name.endswith("_VERSION")}
        requested, why = mise_current(mise, checkout, variables) if variables else (current, None)
        if why:
            return False, why
        root = os.path.realpath(checkout)

        def of_checkout(row: dict) -> bool:
            path = (row.get("source") or {}).get("path")
            return isinstance(path, str) and os.path.dirname(os.path.realpath(path)) == root

        pinned, problems = [], []
        for tool, rows in requested.items():
            if not any(of_checkout(row) for row in rows):
                continue
            for row in current.get(tool, []):
                pin = f"{tool} {row.get('version')}"
                if not of_checkout(row):
                    problems.append(f"{pin} set by {(row.get('source') or {}).get('key')}, which overrides the "
                                    "checkout's pin: unset it")
                elif not row.get("installed"):
                    problems.append(f"{pin} not installed: run fleet_setup")
                elif not row.get("active"):
                    problems.append(f"{pin} installed but not active in {checkout}")
                else:
                    pinned.append(pin)
        if problems:
            return False, "; ".join(problems)
        if not pinned:
            return False, f"{checkout} pins no tool for mise: pull main there, then run fleet_setup"
        return True, ", ".join(pinned) + " as the checkout pins"

    @staticmethod
    def _references() -> tuple:
        """The reference repos row: each recorded checkout that still is a git checkout, which the toolchain hook
        names to a claim's sessions, else the repo in ~/repos, where the checkout's tools look without one; each of
        REFERENCE_REPOS in neither is missing. A WARN, as only a task that reads the repo needs it."""
        repos, recorded = reference_dir(), recorded_references()
        found, home, problems, missing = [], [], [], []
        for name in [*REFERENCE_REPOS, *sorted(set(recorded) - set(REFERENCE_REPOS))]:
            path = recorded.get(name)
            if path is not None:
                if git_checkout(path):
                    found.append(f"{name} at {path}")
                    continue
                problems.append(f"the recorded {name} checkout {path} is no git checkout: {FORGET}")
            if (repos / name / ".git").exists():
                home.append(name)
            elif name in REFERENCE_REPOS:
                missing.append(name)
        parts = found + ([f"{' and '.join(home)} in {repos}"] if home else []) + problems
        if missing:
            parts.append(f"{' and '.join(missing)} missing in {repos}: run fleet_setup, which clones them with your "
                         "own git login, or give it your own checkouts in references; a task that needs one hands "
                         "back at that step")
        return WARN if problems or missing else PASS, "reference repos", "; ".join(parts)

    @staticmethod
    def _disk() -> tuple:
        try:
            usage = shutil.disk_usage(str(Path.home()))
        except OSError as error:
            return False, f"no free disk figure for {Path.home()}: {error.strerror or error}"
        free, total = usage.free, usage.total
        figures = f"{free // (GB // 10) / 10:.1f} GB free of {total / GB:.1f} GB ({100 * free / total:.0f}%)"
        if free < DISK_FLOOR_GB * GB:
            return False, f"{figures}, under the floor of {DISK_FLOOR_GB} GB"
        return True, figures

    @staticmethod
    def _clean(checkout: Path) -> tuple:
        if not (checkout / ".git").exists():
            return False, f"no checkout at {checkout}: run fleet_setup"
        branch = branch_of(checkout)
        status = tracked_changes(checkout)
        head = git(checkout, "rev-parse", "HEAD", check=False).stdout.strip()
        main = git(checkout, "rev-parse", "--verify", "-q", "refs/remotes/origin/main", check=False).stdout.strip()
        if status.returncode:
            return False, f"git status failed: {failure(status)}"
        problems = []
        if branch != "main":
            problems.append(f"on {branch}, not main" if branch else "HEAD is detached, not on main")
        if status.stdout.strip():
            problems.append("uncommitted changes to tracked files")
        if not main:
            problems.append("no origin/main")
        elif head != main:
            problems.append(f"at {head[:9]}, origin/main is {main[:9]}")
        if problems:
            return False, f"{checkout}: " + "; ".join(problems)
        return True, f"{checkout}: clean main at {head[:9]}, as origin/main"

    # --- fleet_take_task ---------------------------------------------------------------------------------------

    def take_task(self, issue: int | None = None, feature: int | None = None) -> tuple:
        if issue is not None and feature is not None:
            raise FleetError("name an issue or a feature, not both")
        checkout = pepfleet.checkout_path()
        if not (checkout / ".git").exists():
            raise FleetError(f"no checkout at {checkout}: run fleet_setup first")
        mise = mise_cli()
        if mise is None:
            raise FleetError("mise is not installed, and the task's worktree needs its toolchain: run fleet_setup "
                             "first")
        named = issue is not None or feature is not None
        title = url = None
        if issue is None:
            offered = capabilities(docker_answers(), deploymate_rows())
            task = pepfleet.request("GET", "/v1/donor/next", {"capabilities": ",".join(offered), "feature": feature})
            issue, title, url = task.get("issue"), task.get("title"), task.get("url")
            if isinstance(issue, bool) or not isinstance(issue, int) or issue < 1:
                raise FleetError(f"the broker named no task: {json.dumps(task)}")
        earlier = pepfleet.read_claim(issue)  # taken on this machine before, maybe in a session at work
        asked = time.time()  # a release noted before it ended no window the broker's answer names
        statuses = []
        try:
            claimed = pepfleet.request("POST", f"/v1/donor/claims/{issue}", {"named": "true" if named else None},
                                       timeout=CLAIM_SECONDS, retry=True, statuses=statuses)
        except FleetError as error:
            # A refusal of the first attempt made no claim; after a retry an earlier attempt may have made one.
            if isinstance(error, BrokerError) and len(statuses) < 2:
                raise
            raise FleetError(f"{error}. The claim of #{issue} may have landed all the same: take it again with "
                             f"issue {issue}, or run fleet_release with issue {issue}") from None
        # The broker renews a live claim of this donor's instead of making a new one, maybe a session's at work. A
        # broker older than the result field renews one without saying so: a claim this machine held counts as renewed.
        # A take sent again after a server error may find the claim its first attempt made or a session's at work, and
        # cannot tell which: it counts as renewed, as a release after a later failure would end that session's claim.
        retried = len(statuses) > 1
        renewed = claimed.get("result") == "renewed" or ("result" not in claimed and (earlier is not None or retried))
        here = same_window(earlier, claimed)
        opened = not renewed or (here and opened_here(earlier))  # this machine opened the window the answer names
        # tailscale status runs only for a renewal whose line would name the machine that opened the claim.
        this_machine = not opened and claimed_here(claimed)
        renewal = None
        if renewed:
            renewal = renewal_line(issue, claimed, earlier if here else None, statuses[0] if retried else None,
                                   this_machine)
        made = {}
        try:
            return self._prepare(checkout, mise, issue, title, url, claimed, asked, renewed, opened, renewal,
                                 made), False
        except Exception as error:
            why = str(error) if isinstance(error, FleetError) else f"{type(error).__name__}: {error}"
            left = f" The worktree {made['worktree']} stays." if "worktree" in made else ""
            if renewed:
                other = other_session(claimed, this_machine)
                if here and opened:
                    since = "it was yours before"
                elif here:
                    since = ("it was yours before" + (" and is this machine's" if this_machine else "") +
                             f", but this machine has no note that it opened it, so {other} may be at work on it, "
                             "whose claim a fleet_release here ends too")
                elif retried and this_machine:
                    since = (f"the broker answered HTTP {statuses[0]} first and then had it as this machine's claim: "
                             "the first attempt may have made it, or another session on this machine holds it, whose "
                             "claim a fleet_release here ends too")
                elif retried:
                    since = (f"the broker answered HTTP {statuses[0]} first and then had it as yours: the first "
                             "attempt may have made it, or a session elsewhere holds it, whose claim a fleet_release "
                             "here ends too")
                else:
                    since = (("it was this machine's before" if this_machine else "it was yours before") +
                             f", and with no record of it here {other} may be at work on it, whose claim a "
                             "fleet_release here ends too")
                raise FleetError(f"renewed your claim on #{issue}, then failed: {why}. The claim stays, as {since}; "
                                 f"take it again, or run fleet_release with issue {issue}.{left}") from None
            try:
                pepfleet.request("DELETE", f"/v1/donor/claims/{issue}", timeout=pepfleet.RELEASE_SECONDS, retry=True)
                released = "released the claim again"
            except FleetError as release_error:
                released = f"could not release the claim: {release_error}; run fleet_release with issue {issue}"
            else:
                claimed_at = usage.started_at(claimed)
                if claimed_at:
                    usage.keep(issue, claimed_at, time.time(), made.get("worktree"), ending=True)
            pepfleet.forget_claim(issue)
            self.store.forget(issue)
            raise FleetError(f"claimed #{issue}, then failed: {why}. {released}.{left}") from None

    def _prepare(self, checkout: Path, mise: str, issue: int, title, url, claimed: dict, asked: float,
                 renewed: bool, opened: bool, renewal: str | None, made: dict) -> str:
        mine = file_at(pepfleet.key_file(issue))  # the key pair as the broker's answer found it
        session = claimed.get("session")
        if not is_uuid(session):
            raise FleetError("the broker's claim answer names no claim session, so the task skill could not take the "
                             "claim: the broker is older than this plugin; ask a fleet operator to update it")
        base = claimed.get("base_branch", "main")  # a broker older than the base branch field
        if not isinstance(base, str) or not base or \
                git(checkout, "check-ref-format", f"refs/heads/{base}", check=False).returncode:
            raise FleetError(f"the broker's claim answer names no base branch git takes: {base!r}")
        untitled = None  # why the title could not be read
        if not isinstance(title, str) or not title:
            title = None
            try:
                title, url = self._issue(issue)
            except FleetError as error:  # the title names the branch and nothing else, so the claim goes on without it
                untitled = str(error)
        git(checkout, "fetch", "--prune", "--quiet", "origin")
        self._fast_forward(checkout)
        if git(checkout, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{base}^{{commit}}",
               check=False).returncode:
            raise FleetError(f"origin has no branch {base}, the issue's base branch")
        # A renewed claim keeps its record's worktree, where the renew hook finds its sessions; planned again, the
        # worktree moves when the title read fails on one take only. A new claim plans afresh: others may have pushed.
        kept = kept_worktree(pepfleet.read_claim(issue)) if renewed else None
        if kept:
            branch, worktree = kept
            start = "the worktree of the renewed claim"
        else:
            branch, start, worktree = plan_worktree(checkout, issue, title or "", base)
            if worktree.exists():
                if branch_of(worktree) != branch:
                    raise FleetError(f"{worktree} exists and is not on {branch}: move it aside, then take the task "
                                     "again")
                start = "the worktree an earlier take left"
            elif git(checkout, "rev-parse", "--verify", "-q", f"refs/heads/{branch}", check=False).returncode == 0:
                git(checkout, "worktree", "add", str(worktree), branch)
                start = f"the local branch {branch}"
            else:
                git(checkout, "worktree", "add", str(worktree), "-b", branch, start)
        made["worktree"] = worktree
        git(checkout, "config", "extensions.worktreeConfig", "true")
        git(worktree, "config", "--worktree", "remote.origin.pushurl", f"pepfleet::{issue}")
        # The broker pushes the claim's branch and tooling/<n> only, so a global push.followTags would fail every
        # push on a tag.
        git(worktree, "config", "--worktree", "push.followTags", "false")
        # git-lfs's pre-push hook uploads to lfs.pushurl, ahead of lfs.url and origin's URL, through that URL's
        # standalone agent, which sends nothing: git-remote-pepfleet carries the objects to the broker. The .invalid
        # host never resolves (RFC 2606), so a push the agent misses uploads nowhere, and downloads keep the
        # checkout's endpoint: lfs.url, or in a clone over SSH the one git-lfs derives from origin. Without
        # concurrent=false git-lfs starts one agent per transfer slot, eight by default. With no LFS server to ask,
        # git-lfs would refuse a pointer whose object is not local even when GitHub has it; the broker checks that.
        lfs = f"https://pep-fleet.invalid/{issue}"
        for key, value in (("lfs.pushurl", lfs), (f"lfs.{lfs}.standalonetransferagent", "pepfleet"),
                           (f"lfs.{lfs}.locksverify", "false"),
                           ("lfs.customtransfer.pepfleet.path", "git-lfs-pepfleet"),
                           ("lfs.customtransfer.pepfleet.concurrent", "false"),
                           ("lfs.allowincompletepush", "true")):
            git(worktree, "config", "--worktree", key, value)
        # git pushes to every push URL, and the checkout's or the global config's add to the worktree's.
        others = [value for value in git(worktree, "config", "--get-all", "remote.origin.pushurl").stdout.split()
                  if value != f"pepfleet::{issue}"]
        if others:
            raise FleetError(f"origin has the push URL {', '.join(others)} besides the broker's, and git would push "
                             "there too: remove it with `git config --unset-all remote.origin.pushurl` in the "
                             "checkout, or with --global, then take the task again")
        # The task's branch may pin a tool the checkout's main does not.
        why = mise_install(mise, worktree, INSTALL_SECONDS, brew_bins())
        if why:
            raise FleetError(f"no toolchain in {worktree}: {why}")
        modules = self._node_modules(checkout, worktree, mise, issue)
        key = pepfleet.key_file(issue)
        if not renewed or not key.exists():
            # A new claim gets a key pair of its own; a renewed one keeps the pair made for it.
            for path in (key, key.with_name(key.name + ".pub")):
                path.unlink(missing_ok=True)
            result = run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"pep-fleet #{issue}", "-f",
                          str(key)], timeout=60)
            if result.returncode:
                raise FleetError(f"no SSH key: {failure(result)}")
            mine = file_at(key)
        # Under the renew lock the hook's end() and forget_claim take, made if missing so that it holds: a release
        # noted since the broker's answer leaves the claim's record stopped or gone.
        with pepfleet.renew_lock(issue, create=True):
            claimed_at = usage.claimed(issue, claimed, str(worktree), asked)
            released = usage.released(issue, claimed_at)
            if released is None:
                pepfleet.write_claim({"issue": issue, "title": title, "url": url, "branch": branch,
                                      "worktree": str(worktree), "checkout": str(checkout), "key": str(key),
                                      "session": session, "base_branch": base,
                                      "taken_at": pepfleet.stamp(time.time()), "holder": claimed.get("holder"),
                                      "claimed_at": claimed_at, **({"opened": claimed_at} if opened else {})})
                pepfleet.renew_due(issue, time.time() + pepfleet.RENEW_EVERY)
            elif pepfleet.read_claim(issue) is None:
                if file_at(key) == mine:
                    pepfleet.delete_claim(issue)  # the renew time the lock made and the key pair, as fleet_release does
                else:  # a take of a new claim made its key pair since, and writes its record once this lock is free
                    pepfleet.renew_file(issue).unlink(missing_ok=True)
        head = [claim_head(issue, claimed, renewed) + (f": {title}" if title else "") + (f" ({url})" if url else ""),
                *([renewal] if renewal else [])]
        if untitled:
            named = ", so the branch is named after the issue number alone" if branch == f"{issue}-{slug('')}" else ""
            head.append(f"title: not read ({untitled}){named}")
        head += [f"worktree: {worktree} on {branch}, from {start}",
                 "toolchain: mise install done in the worktree", *([modules] if modules else [])]
        newer = newer_plugin()
        plugin = [f"{WARN} plugin: {newer}"] if newer else []  # ahead of the last lines, which the skill hands on
        if released is not None:
            self.store.forget(issue)
            return "\n".join([*head, *plugin, f"released: #{issue} was released at {released}, while its worktree "
                                              "was being made, so this machine does not renew the claim. The "
                                              "worktree stays; to work on the task, take it again with issue "
                                              f"{issue}."])
        return "\n".join([
            *head,
            f"pushes: `git push origin {branch}` goes through the broker; `--force-with-lease` forces",
            f"SSH key: {key}",
            *plugin,
            "",
            f"Start Claude Code in {worktree} and say: {PROMPT.format(issue=issue, session=session)}",
        ])

    def _node_modules(self, checkout: Path, worktree: Path, mise: str, issue: int) -> str | None:
        """The take's line on the worktree's webapps/node_modules, None for a worktree without webapps/package.json.
        One the worktree has already, as a renewed claim's may, stays as it is. Else a copy-on-write clone of the
        checkout's when package.json and bun.lock match it, or a frozen bun install. A failure is the line and leaves
        no node_modules of its own, so the claim and its worktree stay and a later install starts clean."""
        webapps = worktree / WEBAPPS
        if not os.path.isfile(webapps / "package.json"):  # False, not an error, for a webapps it cannot read
            return None
        target = webapps / "node_modules"
        if os.path.lexists(target):
            return f"node_modules: the worktree has {WEBAPPS}/node_modules already, which stays as it is"
        source = checkout / WEBAPPS / "node_modules"
        try:
            if same_files(checkout / WEBAPPS, webapps, ("package.json", "bun.lock")) and source.is_dir() \
                    and not source.is_symlink():
                done = (f"cloned the checkout's {WEBAPPS}/node_modules, as {WEBAPPS}/package.json and "
                        f"{WEBAPPS}/bun.lock match it")
                why = clone_tree(source, target, self.platform)
            else:
                done = f"bun install --frozen-lockfile done in {WEBAPPS}/"
                why = self._bun_install(mise, webapps, issue)
        except Exception as error:  # this step fails no take
            why = str(error) if isinstance(error, FleetError) else f"{type(error).__name__}: {error}"
        if why is None:
            return f"node_modules: {done}"
        why = " ".join(why.split())  # one line, whatever the broker's or a tool's error text holds
        return (f"node_modules: not prepared: {why}. Install it in {webapps} with "
                f"`PDX_FEED_TOKEN=$(pep-fleet-token ado --issue {issue}) bun install --frozen-lockfile`")

    def _bun_install(self, mise: str, webapps: Path, issue: int) -> str | None:
        """`bun install --frozen-lockfile` in webapps with the claim's Azure DevOps token for the package feed, which
        lives in bun's environment alone: None, or why it failed. A failed install leaves no node_modules."""
        try:
            token = self.store.get("ado", issue)["token"]
        except FleetError as error:
            return f"no Azure DevOps token for the package feed: {error}"
        listed = run([mise, "bin-paths"], cwd=str(webapps), timeout=60, extra_path=brew_bins())
        if listed.returncode:
            return mise_failure(listed)
        # The tools the worktree pins ahead of PATH, as the toolchain hook puts them: bun, and the node its scripts run.
        bins = [line.strip() for line in listed.stdout.splitlines() if line.strip()]
        path = os.pathsep.join([*bins, pepfleet.tool_env(brew_bins())["PATH"]])
        result = run(["bun", "install", "--frozen-lockfile"], cwd=str(webapps), timeout=NODE_MODULES_SECONDS,
                     extra_env={"PATH": path, "PDX_FEED_TOKEN": token})
        if not result.returncode:
            return None
        # Only after bun ran: a clone leaves nothing at node_modules, and what is there then is not the step's.
        shutil.rmtree(webapps / "node_modules", ignore_errors=True)
        return failure(result).replace(token, "<token>")

    def _issue(self, issue: int) -> tuple:
        """The issue's title and URL from GitHub, with the claim's token."""
        token = self.store.get("github", issue)
        repository = token.get("repository")
        if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
            raise FleetError(f"the broker's token names no repository: {repository!r}")
        headers = {"Authorization": f"Bearer {token['token']}", "Accept": "application/vnd.github+json",
                   "User-Agent": "pep-fleet"}
        address = f"{pepfleet.github_api()}/repos/{repository}/issues/{issue}"
        try:
            status, raw, _ = pepfleet.resend(lambda: pepfleet.http("GET", address, headers=headers, timeout=30,
                                                                   proxies=True))
        except (OSError, ValueError, HTTPException) as error:  # HTTPException: an answer cut off after its headers
            raise FleetError(f"GitHub did not answer for #{issue}: {error}") from None
        answer = pepfleet.json_or_none(raw)
        if status != 200 or not isinstance(answer, dict) or not isinstance(answer.get("title"), str):
            raise FleetError(f"GitHub answered HTTP {status} for #{issue}")
        return answer["title"], answer.get("html_url")

    @staticmethod
    def _fast_forward(checkout: Path) -> None:
        """Move a clean main of the checkout to the origin/main just fetched, so fleet_health stays green."""
        dirty = tracked_changes(checkout)
        if branch_of(checkout) == "main" and dirty.returncode == 0 and not dirty.stdout.strip():
            git(checkout, "merge", "--ff-only", "--quiet", "origin/main", check=False)

    # --- fleet_status, fleet_wait and fleet_release -------------------------------------------------------------

    def status(self) -> tuple:
        lines = []
        try:
            who = pepfleet.request("GET", "/v1/donor/whoami")
            lines.append(f"you: {who.get('login')} as {who.get('host')}, {a(who.get('kind'))}; naming an issue or "
                         f"a feature, {a(who.get('named_kind'))}")
            lines.append(f"broker: {pepfleet.broker_url()}")
        except FleetError as error:
            lines.append(f"broker: not reached: {error}")
        lines.append(f"checkout: {pepfleet.checkout_path()}")
        records = pepfleet.claims()
        if not records:
            lines.append("claims: none on this machine")
        for record in records:
            worktree = record.get("worktree") or "none"
            gone = "" if os.path.isdir(worktree) else " (gone)"
            stopped = f"; renewing stopped: {record['stopped']}" if record.get("stopped") else ""
            lines.append(f"#{record['issue']} {record.get('branch')}: worktree {worktree}{gone}, key "
                         f"{record.get('key')}, taken {record.get('taken_at')}{stopped}")
        due = usage.pending()
        if due:
            lines.append("usage reports to send at the next start of a pep-fleet MCP server: " + "; ".join(
                f"#{window['issue']} from {window['claimed_at']}"
                + (f" ({window['error']})" if window.get("error") else "") for window in due))
        return "\n".join(lines), False

    @staticmethod
    def wait(issues: list, timeout: int | None) -> tuple:
        """Wait until one of the issues' claims stops: its record gains stopped, which the renew hook writes after a
        claim.py release or a refused renewal, or the record goes, as fleet_release deletes it. An issue without a
        record, or with a stopped one, when the call starts ends the wait at once. Reads the records only, so the
        server runs it beside the other tools."""
        seconds, lines = _bounded(timeout)
        deadline = time.monotonic() + seconds
        first = True
        while True:
            stopped = {}
            for issue in issues:
                record = pepfleet.read_claim(issue)
                if record is None:
                    stopped[issue] = (f"#{issue}: this machine holds no claim on it" if first
                                      else f"#{issue} stopped: its record is gone")
                elif record.get("stopped"):
                    stopped[issue] = f"#{issue} stopped: {record['stopped']}"
            left = deadline - time.monotonic()
            if stopped or left <= 0:
                break
            first = False
            time.sleep(min(WAIT_POLL, left))
        if stopped:
            lines.extend(stopped.values())
            held = [f"#{issue}" for issue in issues if issue not in stopped]
            if held:
                lines.append("still held: " + ", ".join(held))
        else:
            names = ", ".join(f"#{issue}" for issue in issues)
            lines.append(f"none of {names} stopped within {seconds} s" if len(issues) > 1
                         else f"{names} did not stop within {seconds} s")
        return "\n".join(lines), False

    def release(self, issue: int, remove_worktree: bool) -> tuple:
        record = pepfleet.read_claim(issue) or {}
        answer = {}
        try:
            answer = pepfleet.request("DELETE", f"/v1/donor/claims/{issue}", timeout=pepfleet.RELEASE_SECONDS,
                                      retry=True)
            # The broker's message names the issue and says who goes on with it: a fleet host, or a developer or a
            # human.
            message = answer.get("message")
            outcome = message if isinstance(message, str) and message else f"released #{issue}"
        except BrokerError as error:
            if error.status not in (403, 409):
                raise FleetError(f"the broker did not release #{issue}: {error}. The local record stays; try "
                                 "again.") from None
            outcome = f"the broker holds no claim of yours on #{issue}: {error.message}"
        ended = time.time()
        claimed_at = usage.started_at(answer) or usage.started_at(record)
        try:
            if claimed_at:
                # Before forget_claim: a fleet_take_task that renewed the claim then sees the release under the renew
                # lock and writes no record, or wrote its record before forget_claim deletes it.
                usage.keep(issue, claimed_at, ended, record.get("worktree"), ending=True)
        finally:  # the broker released the claim, so a keep that failed leaves no record to renew
            gone = pepfleet.forget_claim(issue)
            self.store.forget(issue)
        lines = [outcome, "deleted the claim's record and SSH key pair" if gone else "no local record of the claim"]
        if claimed_at:
            lines.append("usage: " + usage.report(issue, claimed_at))
        else:
            lines.append("usage: not reported: the broker keeps no window for this claim, as for one taken before "
                         "it kept them, and would refuse a report")
        if remove_worktree:
            lines.append(remove_worktree_of(record))
        elif record.get("worktree"):
            lines.append(f"the worktree {record['worktree']} stays: remove it with `git worktree remove` once you "
                         "no longer need it")
        return "\n".join(lines), False

    # --- fleet_preflight ---------------------------------------------------------------------------------------

    def preflight(self, sha: str | None, timeout: int | None) -> tuple:
        """Without sha, send the branch HEAD is on, the claim's or tooling/<n>, which starts the broker's run of its
        tip or gets the run it holds of that commit; with sha, read the run of that commit. Then read the run again
        until it ends, the timeout passes or the broker asks for a wait that ends after it. The claim's worktree is the
        MCP server's directory. Runs beside the other tools, as fleet_wait does."""
        seconds, lines = _bounded(timeout)
        deadline = time.monotonic() + seconds
        try:
            directory = os.getcwd()
        except OSError as error:  # the directory Claude Code started in is gone
            raise FleetError(f"no working directory: {error}") from None
        issue, branch, base = claim_branch(directory)
        if sha is None:
            ref = f"refs/heads/{branch}"
            sha = pepfleet.git_at(directory, "rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()
            record = None
            if has_preflight_script(directory, sha):
                sha, record = self._start_preflight(directory, issue, ref, sha, base)
            if record is None:
                return (f"{branch} at {sha} has no _ci/preflight.sh, as an orphan tooling/{issue} has none: its push "
                        "needs no pass, so no pre-flight runs and nothing was sent"), False
            lines.append(f"sent {branch} at {sha}: the run checks that commit, not the working tree")
        else:
            record = first_read(issue, sha, deadline)
        # The broker keeps one record per commit, so a start on another base replaces the run asked for.
        base = base or record.get("base")
        unread, asked = None, 0  # asked: the seconds the broker's last refusal says to wait
        while record.get("state") == "running" and record.get("base") == base:
            left = deadline - time.monotonic()
            if left <= 0 or asked > left:
                break
            time.sleep(max(asked, min(PREFLIGHT_POLL, left)))
            try:
                record, unread, asked = read_preflight(issue, sha), None, 0
            except FleetError as error:  # a broker that does not answer, or answers 502 to 504, is read again
                if isinstance(error, BrokerError) and error.status not in pepfleet.RETRY_STATUSES:
                    raise FleetError(f"the broker shows no pre-flight of {sha} for #{issue}: {error}") from None
                unread, asked = str(error), getattr(error, "retry_after", None) or 0
        text, failed = preflight_answer(issue, sha, base, record, seconds, unread, asked)
        return "\n".join([*lines, *text]), failed

    def _start_preflight(self, directory: str, issue: int, ref: str, sha: str, base: str | None) -> tuple:
        """(sha, record) of the broker's run of the branch's tip, which the bundle of the branch starts; (sha, None),
        nothing sent, when that tip is a later commit than the caller's sha and has no _ci/preflight.sh."""
        repository = self.store.get("github").get("repository")
        if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
            raise FleetError(f"the broker's token names no repository: {repository!r}")
        exclude, _ = pepfleet.bundle_exclusions(ref, sha, pepfleet.github_heads(issue, repository, directory),
                                                directory)
        bundle = pepfleet.make_bundle(ref, exclude, directory)
        # The bundle holds the branch as git found it then, past the caller's sha when a commit came in between,
        # which needs no pass either without _ci/preflight.sh.
        tip = pepfleet.bundle_tip(bundle, ref) or sha
        if tip != sha and not has_preflight_script(directory, tip):
            return tip, None
        sha = tip
        try:
            # sha lets the broker answer a pass it holds of the commit while no machine is free.
            record = pepfleet.request("POST", f"/v1/donor/claims/{issue}/preflight", {"base": base, "sha": sha},
                                      body=bundle, content_type="application/octet-stream",
                                      timeout=PREFLIGHT_START_SECONDS)
        except BrokerError as error:
            running = COMMIT_IN_TEXT.search(error.message) if error.status == 409 else None
            then = ""
            if running:
                then = f". fleet_preflight with sha {running[0]} reads the run that goes on"
            elif error.retry_after:
                then = f". Wait {error.retry_after} s, then start it again with fleet_preflight"
            raise FleetError(f"the broker started no pre-flight of {sha}: {error}{then}") from None
        if record.get("sha") != sha:
            raise FleetError(f"the broker answered a run of {record.get('sha')}, not of {sha}")
        return sha, record


def mise_cli() -> str | None:
    return pepfleet.which("mise", brew_bins())


def mise_install(mise: str, directory: Path, timeout: float, extra_path: tuple) -> str | None:
    """`mise install` in directory: None, or why it failed."""
    result = run([mise, "install"], cwd=str(directory), timeout=timeout, extra_path=extra_path,
                 extra_env={"MISE_YES": "1"})
    return mise_failure(result) if result.returncode else None


def mise_current(mise: str, checkout: Path, extra_env=None) -> tuple:
    """({tool: rows} of `mise ls --current --json` in the checkout, None), or (None, why it failed)."""
    result = run([mise, "ls", "--current", "--json"], cwd=str(checkout), timeout=60, extra_path=brew_bins(),
                 extra_env=extra_env)
    listed = pepfleet.json_or_none(result.stdout.encode()) if result.returncode == 0 else None
    if not isinstance(listed, dict):
        return None, mise_failure(result) if result.returncode else "mise ls --current --json printed no list"
    return {tool: [row for row in rows if isinstance(row, dict)]
            for tool, rows in listed.items() if isinstance(rows, list)}, None


def mise_failure(result) -> str:
    """Why a mise command failed: its first error line, not the version and --verbose lines that follow it."""
    errors = [line.strip()[len("mise ERROR"):].strip() for line in (result.stderr or "").splitlines()
              if line.strip().startswith("mise ERROR")]
    errors = [error for error in errors if error and not error.startswith(("Version:", "Run with --verbose"))]
    if not errors:
        return failure(result)
    return f"mise {' '.join(str(part) for part in result.args[1:3])} exited {result.returncode}: {errors[0]}"


def counted(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def remove_worktree_of(record: dict) -> str:
    """fleet_release's line on the claim's worktree when asked to remove it. A clean worktree, where git status lists
    nothing, untracked files counted and ignored ones not, on the claim's branch, whose HEAD is on origin after a
    fetch, goes with git worktree remove and then its branch, at the commit checked. Anything else keeps it, and the
    line says why."""
    worktree = record.get("worktree")
    if not isinstance(worktree, str) or not worktree:
        return "no worktree removed: this machine has no record of the claim's worktree"
    path = Path(worktree)
    if not path.is_dir():
        return f"no worktree removed: {worktree} is gone"
    stays = f"the worktree {worktree} stays"
    changed = git(path, "--no-optional-locks", "status", "--porcelain", check=False)
    if changed.returncode:
        return f"{stays}, as git status failed there: {git_reason(changed)}"
    paths = len(changed.stdout.splitlines())
    if paths:
        return f"{stays}, as git status lists {counted(paths, 'changed or untracked path')} in it"
    branch, current = record.get("branch"), branch_of(path)
    if not isinstance(branch, str) or not branch or current != branch:
        on = f"it is on {current}" if current else "its HEAD is detached"
        return f"{stays}, as {on}, not on the claim's branch {branch}"
    checkout = Path(record.get("checkout") or pepfleet.checkout_path())
    # Fetched as fleet_take_task fetches, with the checkout's own credentials: a pushed branch, or one a merged pull
    # request brought into the base branch, is then on origin.
    fetched = git(checkout, "fetch", "--prune", "--quiet", "origin", check=False)
    if fetched.returncode:
        return f"{stays}, as without a fetch it is not known whether its commits are on origin: {git_reason(fetched)}"
    head = git(path, "rev-parse", "--verify", "-q", "HEAD", check=False)
    sha = head.stdout.strip()
    ahead = git(path, "rev-list", "--count", sha, "--not", "--remotes=origin", check=False) if sha else head
    if head.returncode or ahead.returncode or not ahead.stdout.strip().isdigit():
        return f"{stays}, as git rev-list failed there: {git_reason(ahead)}"
    commits = int(ahead.stdout)
    if commits:
        return f"{stays}, as {counted(commits, 'commit')} of its HEAD {'is' if commits == 1 else 'are'} on no " \
               "branch of origin"
    # A take of the issue since the release may have found this worktree and made it its own.
    again = pepfleet.read_claim(record["issue"]) if isinstance(record.get("issue"), int) else None
    if again and again.get("worktree") == worktree:
        return f"{stays}, as a new claim on #{record['issue']} holds it"
    # Without --force, so git refuses a worktree that changed since the check.
    removed = git(checkout, "worktree", "remove", worktree, check=False)
    if removed.returncode:
        return f"{stays}, as git worktree remove failed: {git_reason(removed)}"
    # Only at the commit checked: a commit made since the check keeps the branch.
    deleted = git(checkout, "update-ref", "-d", f"refs/heads/{branch}", sha, check=False)
    if deleted.returncode:
        return f"removed the worktree {worktree}; its branch {branch} stays, as git update-ref -d failed: " \
               f"{git_reason(deleted)}"
    return f"removed the worktree {worktree} and its branch {branch}"


def claim_branch(directory: str) -> tuple:
    """(issue, the branch HEAD is on, base branch or None) of the claim whose worktree holds the directory, while that
    branch is the claim's or tooling/<n>. FleetError anywhere else."""
    try:
        issue = pepfleet.claim_at(directory)
    except OSError as error:
        raise FleetError(f"{directory} is in no claim's worktree that git can read: {error}") from None
    record = pepfleet.read_claim(issue) if issue is not None else None
    if record is None:
        raise FleetError(f"{directory} is in no worktree of a claim this machine holds: run fleet_preflight in a "
                         "Claude Code session started in the claim's worktree")
    branch, current, tooling = record.get("branch"), branch_of(Path(directory)), f"tooling/{issue}"
    if current != tooling and (not isinstance(branch, str) or not branch or current != branch):
        on = f"on {current}" if current else "on a detached HEAD"
        raise FleetError(f"{directory} is {on}, not on {branch}, the branch of the claim on #{issue}, or on "
                         f"{tooling}: the broker runs the pre-flight of the claim's branch or of {tooling} only")
    base = record.get("base_branch")
    return issue, current, base if isinstance(base, str) and base else None


def has_preflight_script(directory: str, sha: str) -> bool:
    """Whether the commit's tree has _ci/preflight.sh: a commit without it needs no pass."""
    return not pepfleet.git_at(directory, "cat-file", "-e", f"{sha}:_ci/preflight.sh", check=False).returncode


def read_preflight(issue: int, sha: str) -> dict:
    """The broker's record of the claim's run of the commit."""
    return pepfleet.request("GET", f"/v1/donor/claims/{issue}/preflight/{sha}", timeout=PREFLIGHT_READ_SECONDS)


def first_read(issue: int, sha: str, deadline: float) -> dict:
    """The record of the run a call's sha names. A refusal that asks for a wait is read again after it, where the wait
    ends by the deadline."""
    while True:
        try:
            return read_preflight(issue, sha)
        except BrokerError as error:
            if error.status == 404:
                raise FleetError(f"the broker holds no pre-flight of {sha} for #{issue}: start one with "
                                 "fleet_preflight without sha, with HEAD at that commit") from None
            asked = error.retry_after if error.status in pepfleet.RETRY_STATUSES else None
            if not asked or asked > deadline - time.monotonic():
                then = f". Wait {asked} s, then fleet_preflight with sha {sha} reads it" if asked else ""
                raise FleetError(f"the broker shows no pre-flight of {sha} for #{issue}: {error}{then}") from None
        time.sleep(asked)


def preflight_answer(issue: int, sha: str, base: str | None, record: dict, seconds: int, unread: str | None,
                     asked: int) -> tuple:
    """(lines, failed) of fleet_preflight's answer on the broker's record of a run. The record's cube, the machine the
    run ran on, stays out. asked is the wait in seconds that a refused last read named, 0 for none."""
    state, on, again = record.get("state"), record.get("base"), f"fleet_preflight with sha {sha}"
    head = f"#{issue}: the pre-flight of {sha} on {on}"
    finished = f" at {record['finished_at']}" if isinstance(record.get("finished_at"), str) else ""
    if on != base:
        return [f"#{issue}: the broker's record of {sha} is a run on {on}, not on {base}, the claim's base: a start on "
                f"{on} replaced the run on {base}. Start it again with fleet_preflight"], True
    if state == "passed":
        return [f"{head} passed{finished}", f"pass record: {record.get('line')}"], False
    if state == "running":
        started = f"it started at {record.get('started_at')}"
        then = f"{again} reads it again and waits up to its timeout; a run may take 90 minutes"
        if asked:
            lines = [f"{head} was running when the broker last showed it; {started}. The broker asks for a wait of "
                     f"{asked} s before the next read, which ends after this call's timeout of {seconds} s. After that "
                     f"wait, {then}"]
        else:
            lines = [f"{head} still runs after a wait of {seconds} s; {started}. {then}"]
        return lines + ([f"the last read got no answer: {unread}"] if unread else []), False
    if state not in ("failed", "error"):
        raise FleetError(f"the broker's record of {sha} has no state fleet_preflight knows: {state!r}")
    tail = record.get("tail")
    tail = tail.splitlines() if isinstance(tail, str) else []
    shown = tail[-PREFLIGHT_TAIL:]
    lines = [f"{head} {state}{finished}"]
    if not shown:
        return lines + [f"log: the broker's record of the run holds no log lines; {again} reads it again"], True
    kept = f"the last {counted(len(shown), 'line')}" + (f" of the {len(tail)}" if len(shown) < len(tail) else "")
    lines.append(f"log: {kept} the broker keeps with the run's record, which {again} reads again:")
    return lines + [f"  {line}" for line in shown], True


def same_files(left: Path, right: Path, names: tuple) -> bool:
    """Whether each named file is in both directories with the same bytes."""
    try:
        return all((left / name).read_bytes() == (right / name).read_bytes() for name in names)
    except OSError:
        return False


def clone_tree(source: Path, target: Path, platform: str) -> str | None:
    """Copy the directory source to target copy-on-write where the file system can: clonefile on macOS, reflinks
    elsewhere. The copy is made beside target and moved there once whole, so one that fails or runs past its time
    leaves nothing at target. None, or why it failed."""
    try:
        temp = Path(tempfile.mkdtemp(prefix=f".{target.name}.pep-fleet-", dir=str(target.parent)))
    except OSError as error:
        return f"no copy in {target.parent}: {error.strerror or error}"
    copy = temp / target.name
    command = [MACOS_CP, "-c", "-R"] if platform == "darwin" else ["cp", "-R", "--reflink=auto"]
    try:
        result = run([*command, str(source), str(copy)], timeout=NODE_MODULES_SECONDS)
        if result.returncode:
            return failure(result)
        os.rename(copy, target)
    except OSError as error:
        return f"copied, but not moved to {target}: {error.strerror or error}"
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    return None


def docker_answers(extra_path=()) -> bool:
    return run(["docker", "info"], timeout=30, extra_path=extra_path or brew_bins()).returncode == 0


def capabilities(docker: bool, deploymate: list) -> list:
    """What the machine offers the broker's next: docker while docker info answers, deploymate while every row of
    deploymate_rows passes."""
    offered = ["docker"] if docker else []
    if all(passed for _, passed, _ in deploymate):
        offered.append("deploymate")
    return offered


def deploymate_rows() -> list:
    """The health rows (name, passed, detail) a DeployMate task needs to pass: the broker's env routes answer, and an
    env VM on the tailnet answers on ENV_PORTS."""
    try:
        # A 503 here says the broker runs no DeployMate envs, which no retry changes.
        pepfleet.request("GET", "/v1/donor/envs", timeout=ENVS_SECONDS, retry=False)
        envs = (True, "GET /v1/donor/envs answers")
    except FleetError as error:  # 503 from a broker without its DeployMate CLI
        envs = (False, f"GET /v1/donor/envs: {error}")
    return [("envs", *envs), ("env reach", *env_reach())]


def env_reach() -> tuple:
    """(passed, detail): an env VM online on the tailnet answers TCP on each of ENV_PORTS, REACH_PEERS of them tried at
    most, all at once. No env VM online passes, so a machine takes its first DeployMate task before any env exists."""
    try:
        status = pepfleet.tailscale_status()
    except FleetError as error:
        return False, str(error)
    if status.get("BackendState") != "Running":  # a stopped client lists no peer online
        return False, f"Tailscale is {status.get('BackendState') or 'not running'}, so no env VM is in reach"
    peers = pepfleet.tagged_peers(status, ENV_TAG)
    if not peers:
        return True, f"no {ENV_TAG} peer is online, so there is no env VM to reach yet"
    ports = " and ".join(str(port) for port in ENV_PORTS)
    tried = peers[:REACH_PEERS]
    probes = [(ipv4, port) for _, ipv4 in tried for port in ENV_PORTS]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(probes)) as pool:
        answers = dict(zip(probes, pool.map(lambda probe: tcp_refusal(*probe), probes)))
    failures = []
    for name, ipv4 in tried:
        refused = [f"{port} {answers[(ipv4, port)]}" for port in ENV_PORTS if answers[(ipv4, port)]]
        if not refused:
            return True, f"{name} ({ipv4}) answers on {ports}"
        failures.append(f"{name} ({ipv4}): {', '.join(refused)}")
    of = f", of {len(peers)} online," if len(peers) > len(tried) else ""
    return False, (f"none of the {len(tried)} {ENV_TAG} peers tried{of} answers on both {ports}: "
                   + "; ".join(failures))


def tcp_refusal(host: str, port: int) -> str | None:
    """None when host takes a TCP connection on port within REACH_SECONDS, else why not."""
    try:
        with socket.create_connection((host, port), timeout=REACH_SECONDS):
            return None
    except OSError as error:
        return error.strerror or str(error) or type(error).__name__


def reference_dir() -> Path:
    """Where the reference checkouts live, the directory the checkout's own tools read them from."""
    return Path.home() / "repos"


def reference_urls(checkout: Path) -> dict:
    """{repo: clone URL} of the rows of the "Clone URLs" table in the checkout's REFERENCE_NOTE; {} without it."""
    try:
        text = (checkout / REFERENCE_NOTE).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    urls, inside = {}, False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip() == "## Clone URLs"
        elif inside:
            row = REFERENCE_ROW.fullmatch(line.strip())
            if row:
                urls[row[1].strip()] = row[2]
    return urls


def reference_variable(name: str) -> str:
    """The variable that names the donor's own checkout of a reference repo to the checkout's tools: the name
    upper-cased with - as _, REFERENCE_REPO_PP_SERVICES; any other character a shell name cannot hold is _ too."""
    return "REFERENCE_REPO_" + re.sub(r"[^A-Z0-9_]", "_", name.upper())


def recorded_references() -> dict:
    """{repo: absolute path} of the donor's own reference checkouts fleet_setup recorded."""
    recorded = pepfleet.config().get("references")
    if not isinstance(recorded, dict):
        return {}
    return {name: path for name, path in recorded.items()
            if isinstance(name, str) and isinstance(path, str) and os.path.isabs(path)}


def git_checkout(path: str) -> bool:
    """Whether path holds git's metadata: a .git directory, or a .git file, as a linked worktree has, whose gitdir is
    still there. refgrep only asks that .git exists, and its git commands fail where the gitdir is gone."""
    dot_git = os.path.join(path, ".git")
    if os.path.isdir(dot_git):
        return True
    try:
        with open(dot_git) as stream:
            line = stream.readline()
    except (OSError, UnicodeDecodeError):
        return False
    return line.startswith("gitdir: ") and os.path.isdir(os.path.join(path, line[len("gitdir: "):].strip()))


def own_checkout(given: str, url: str) -> tuple:
    """(the resolved top level of the git working tree the path given names, None) when its origin is the repository
    url names, else (None, why not). Only reads the checkout."""
    path = os.path.expanduser(given)
    if not os.path.isabs(path):
        return None, f"{given} is a relative path: give an absolute one, or one that starts with ~"
    if not os.path.isdir(path):
        return None, f"{path} is no directory"
    result = git(Path(path), "rev-parse", "--show-toplevel", check=False, timeout=60, extra_env=READ_ONLY)
    if result.returncode:
        return None, f"{path} is no git checkout: {git_fatal(result) or failure(result)}"
    top = os.path.realpath(result.stdout.strip())
    if os.path.realpath(path) != top:
        return None, f"{path} is inside the checkout {top}, not its top level: give {top}"
    # get-url, not the config value: with url.<base>.insteadOf applied, it is the URL git fetches from.
    result = git(Path(top), "remote", "get-url", "origin", check=False, timeout=60, extra_env=READ_ONLY)
    origin = result.stdout.strip()
    if result.returncode or not origin:
        return None, f"{top} has no remote origin, so it is no clone of {url}"
    if not same_repository(origin, url):
        # A rule may rewrite url itself, to an alias of its server: then url as git fetches it is compared.
        fetched = git(Path(top), "ls-remote", "--get-url", "--", url, check=False, timeout=60,
                      extra_env=READ_ONLY).stdout.strip()
        if not (fetched and same_repository(origin, fetched)):
            return None, f"{top} is a clone of {without_password(origin)}, not {url}"
    return top, None


def ado_repository(url: str) -> tuple | None:
    """(organisation, project, repository) of an Azure DevOps URL, lower case and percent-decoded; None for another
    URL."""
    bare = _bare(url)
    for pattern in ADO_URLS:
        found = pattern.fullmatch(bare)
        if found:
            org, project, repo = (urllib.parse.unquote(part or "").lower()
                                  for part in found.group("org", "project", "repo"))
            return org, project or repo, repo
    return None


def same_repository(origin: str, url: str) -> bool:
    """Whether two clone URLs name one repository: on Azure DevOps by organisation, project and name, whatever the
    URL's form; elsewhere by host and path without scheme, login or .git, ignoring case."""
    ado_origin, ado_url = ado_repository(origin), ado_repository(url)
    if ado_origin or ado_url:
        return ado_origin == ado_url
    return _host_path(origin) == _host_path(url)


def _bare(url: str) -> str:
    """The URL without surrounding blanks, a trailing / or .git."""
    bare = url.strip().rstrip("/")
    return (bare[:-len(".git")] if bare.lower().endswith(".git") else bare).rstrip("/")


def _host_path(url: str) -> str:
    bare = _bare(url)
    scheme = re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", bare)
    if scheme:
        bare = bare[scheme.end():]
    else:
        scp = re.fullmatch(r"(?:[^@/:]+@)?([^/:]+):(.*)", bare)  # git's [user@]host:path
        if scp:
            bare = f"{scp[1]}/{scp[2]}"
    return urllib.parse.unquote(re.sub(r"^[^@/]*@", "", bare)).lower()


def without_password(url: str) -> str:
    """The URL with no password after its login, for a line the developer's transcript keeps."""
    return re.sub(r"^([A-Za-z][A-Za-z0-9+.-]*://[^/@:]*):[^/@]*@", r"\1@", url.strip())


def clone_reference(url: str, target: Path, extra_path: tuple) -> str | None:
    """Clone a reference repo with the machine's own git credentials, never prompting: None, or why it failed. The
    clone is made beside the target and moved there once whole, so one the timeout stops leaves nothing that looks
    present. Each clone has a staging directory of its own, so a setup that runs at the same time keeps its own."""
    try:
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            return f"{target} exists and is no git checkout"
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = Path(tempfile.mkdtemp(prefix=f".{target.name}.pep-fleet-clone-", dir=str(target.parent)))
    except OSError as error:
        return f"no clone in {target.parent}: {error.strerror or error}"
    result = run(["git", "clone", "--filter=blob:none", "--", url, str(temp)], cwd=str(target.parent),
                 timeout=CLONE_SECONDS, extra_path=extra_path)
    if result.returncode:
        shutil.rmtree(temp, ignore_errors=True)
        fatal = git_fatal(result)
        return f"git clone exited {result.returncode}: {fatal}" if fatal else failure(result)
    try:
        os.replace(temp, target)
    except OSError as error:
        shutil.rmtree(temp, ignore_errors=True)
        return f"cloned, but not moved to {target}: {error.strerror or error}"
    return None


def tool_version(name: str) -> str | None:
    """The version `<name> --version` prints, None when the command is missing, "unreadable" when it prints none."""
    binary = pepfleet.which(name, (os.path.join(str(Path.home()), ".local", "bin"), *brew_bins()))
    if binary is None:
        return None
    result = run([binary, "--version"], timeout=30)
    match = VERSION_LINES[name].search(result.stdout) if result.returncode == 0 else None
    return match.group(1) if match else "unreadable"


def version_numbers(version: object) -> tuple | None:
    """The numeric parts of a version, which compare as numbers: 2.1.100 is above 2.1.99. None for anything else."""
    match = VERSION.fullmatch(version) if isinstance(version, str) else None
    try:
        return tuple(int(part) for part in match.group(1).split(".")) if match else None
    except ValueError:  # a part longer than int() converts, 4300 digits by default
        return None


def pinned_version(pins, name: str):
    """The version a pin file, as parsed, pins name at: None where it pins none, anything else as the file has it."""
    entry = pins.get(name) if isinstance(pins, dict) else None
    return entry.get("version") if isinstance(entry, dict) else None


def behind_pin(checkout: Path, name: str, version: str, pinned: str) -> tuple:
    """(WARN or FAIL, the versions row's part) of a tool older than its pin: a WARN while the pin has stood above it
    for less than PIN_GRACE_SECONDS, else a FAIL, also where git cannot tell since when."""
    part = f"{name} {version} (pinned {pinned}"
    try:
        rose, end = pin_rise(checkout, name, version_numbers(version))
    except FleetError as error:
        return FAIL, f"{part}, but {error})"
    rose -= rose % 60  # to the minute the line shows, so it turns to FAIL at the minute it names
    fails, now = rose + PIN_GRACE_SECONDS, time.time()
    if end and fails > now:
        return FAIL, (f"{part}, but {checkout} is a shallow clone whose history ends at {end[:9]} of {utc(rose)} "
                      f"with the pin above it already: run git -C {checkout} fetch --unshallow)")
    rise = f"the pin rose above it at {utc(rose)}" + (" or before" if end else "")
    if fails > now:
        return WARN, f"{part}, {rise}: a FAIL from {utc(fails)})"
    return FAIL, f"{part}, {rise}: a FAIL since {utc(fails)})"


def pin_rise(checkout: Path, name: str, numbers: tuple) -> tuple:
    """Since when the checkout's pin of name stands above a version of these numbers: (the committer time of the
    oldest commit on HEAD's first-parent history from which on every pin of name stands above them, None). On main
    that is the merge that first raised the pin past them, not the branch's commit nor a later rise. The walk takes
    the commits that changed PIN_FILE from HEAD back, one at a time, and stops at the first that pins name at or
    below them or not at all. Where a shallow clone's history ends with the pin still above them: (the time of the
    commit it ends at, that commit). A FleetError says why the history does not tell."""
    rose, rev = None, "HEAD"
    while True:
        # --no-show-signature: log.showSignature would print a signed commit's check above its line.
        listed = read_history(checkout, "log", "-1", "--first-parent", "--no-show-signature", "--format=%H %ct %P", rev,
                              "--", PIN_FILE).split()
        pinned = pinned_version(pins_at(checkout, listed[0]), name) if listed else None
        pinned_numbers = version_numbers(pinned)
        if not (pinned_numbers and pinned_numbers > numbers):
            if rose is None:
                raise FleetError(f"HEAD's {PIN_FILE} pins {pinned}, so no commit dates the rise")
            return rose, None
        sha, rose, parents = listed[0], int(listed[1]), listed[2:]
        if not parents:
            return rose, (sha if cut_off(checkout, sha) else None)
        rev = parents[0]


def pins_at(checkout: Path, sha: str):
    """The pin file as commit sha holds it, parsed: None where the commit holds none or no JSON there."""
    path = f"{sha}:{PIN_FILE}"
    if git(checkout, "rev-parse", "-q", "--verify", path, timeout=60, check=False).returncode == 1:
        return None
    try:
        return json.loads(read_history(checkout, "cat-file", "blob", path))
    except ValueError:
        return None


def cut_off(checkout: Path, sha: str) -> bool:
    """Whether a commit git walks as having no parent names one in its object: where a shallow clone's history
    ends, unlike a repository's first commit."""
    header = read_history(checkout, "cat-file", "commit", sha).split("\n\n", 1)[0]
    return any(line.startswith("parent ") for line in header.splitlines())


def read_history(checkout: Path, *args: str) -> str:
    """The output of a git command that reads the checkout's history; a FleetError with git's reason when it fails."""
    result = git(checkout, *args, timeout=60, check=False)
    if result.returncode:
        raise FleetError(f"git {args[0]} in {checkout} failed: {git_reason(result)}")
    return result.stdout


def utc(seconds: float) -> str:
    """A time as a line shows it to the developer, to the minute: 2026-12-16 04:30 UTC."""
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(seconds))


def newer_plugin() -> str | None:
    """The detail of the WARN plugin line when Claude Code has installed a newer pep-fleet than the one this server
    runs, else None. Of the installs its installed_plugins.json lists, those in this server's own plugin cache folder
    count, the highest version of them. A file missing, unreadable or of a shape this plugin does not know gives None,
    as a later Claude Code may change it."""
    running = pepfleet.plugin_version()
    newest, numbers = None, version_numbers(running)
    try:
        listing = pepfleet.read_json(pepfleet.plugins_dir() / INSTALLED_PLUGINS)
    except RecursionError:  # JSON nested deeper than the parser goes
        listing = None
    plugins = listing.get("plugins") if isinstance(listing, dict) else None
    if numbers is None or not isinstance(plugins, dict):
        return None
    folder = str(pepfleet.PLUGIN_ROOT.parent)
    for key, entries in plugins.items():
        if not key.startswith("pep-fleet@") or not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path, version = entry.get("installPath"), entry.get("version")
            found = version_numbers(version)
            if found and found > numbers and isinstance(path, str) and parent_is(path, folder):
                newest, numbers = version, found
    if newest is None:
        return None
    return (f"this session's MCP server runs pep-fleet {running}, and Claude Code has installed {newest}; a new "
            f"session loads {newest}")


def parent_is(path: str, folder: str) -> bool:
    """Whether the absolute path's parent, symlinks resolved, is folder. A path that does not exist compares by as
    much of it as does."""
    try:
        return os.path.isabs(path) and os.path.dirname(os.path.realpath(path)) == folder
    except ValueError:  # a NUL in the path
        return False
