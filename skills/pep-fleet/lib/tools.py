"""The MCP tools: fleet_setup, fleet_health, fleet_take_task, fleet_status and fleet_release.

Each tool returns its text and whether it failed. The rules with substance (who may take which task, how a task
runs) live in the broker and in the checkout's own skills; these tools only set the machine up and hand over.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import unicodedata
import uuid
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
VERSION = re.compile(r"\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.-]+)?")
PINNED = ("claude", "codex")
SLUG_LENGTH = 40
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# The fleet dispatcher's prompt: with the claim's session, the task skill takes the broker's claim as its own.
PROMPT = "Run task #{issue} with the `task` skill. Your claim session id is {session}."

_NONE = {"type": "object", "properties": {}, "additionalProperties": False}
TOOLS = [
    {"name": "fleet_setup",
     "description": "Set this Mac up to take PEP fleet tasks: Homebrew, Tailscale, a Docker engine, gh, git-lfs, "
                    "the vinculum checkout and mise. Checks each first and installs only what is missing; one line "
                    "per step.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "checkout": {"type": "string",
                      "description": "Where the vinculum checkout is or goes; default PEP_FLEET_CHECKOUT, else "
                                     "~/repos/vinculum."}}}},
    {"name": "fleet_health",
     "description": "Check this machine: tailnet login, broker, tool versions, the checkout's mise toolchain, "
                    "Docker, free disk, checkout, read token. One PASS or FAIL line per check, then the capabilities "
                    "it offers.",
     "inputSchema": _NONE},
    {"name": "fleet_take_task",
     "description": "Claim a fleet task through the broker and make its worktree with its mise toolchain installed: "
                    "the next free one, a named issue, or the next free one under a feature.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "issue": {"type": "integer", "minimum": 1, "description": "The issue to take."},
         "feature": {"type": "integer", "minimum": 1,
                     "description": "A feature issue: take the next free task under it."}}}},
    {"name": "fleet_status",
     "description": "Who the broker sees, where it is, the claims this machine holds with their worktree and SSH "
                    "key, and the usage reports still to send.",
     "inputSchema": _NONE},
    {"name": "fleet_release",
     "description": "Release a claim: the broker drops it and says who goes on with the issue, its SSH key pair "
                    "and local record go, and the Claude usage of the sessions that began in its worktree goes to the "
                    "broker. The worktree stays.",
     "inputSchema": {"type": "object", "additionalProperties": False, "required": ["issue"], "properties": {
         "issue": {"type": "integer", "minimum": 1, "description": "The claimed issue."}}}},
]
NAMES = {tool["name"] for tool in TOOLS}


def _number(arguments: dict, key: str, required: bool = False) -> int | None:
    value = arguments.get(key)
    if value is None and not required:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FleetError(f"{key} is an issue number")
    return value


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
    origin/<base> already contains is merged work, not an earlier attempt."""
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


def git(directory: Path, *args: str, timeout: float = GIT_SECONDS, check: bool = True):
    """git in directory, with git-lfs found where Homebrew put it."""
    result = run(["git", "-C", str(directory), *args], timeout=timeout, extra_path=brew_bins())
    if check and result.returncode:
        raise FleetError(failure(result))
    return result


def branch_of(directory: Path) -> str:
    """The branch checked out in directory, "" for a detached HEAD."""
    return git(directory, "symbolic-ref", "--short", "-q", "HEAD", check=False).stdout.strip()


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
                return self.setup(checkout)
            if name == "fleet_health":
                return self.health()
            if name == "fleet_take_task":
                return self.take_task(_number(arguments, "issue"), _number(arguments, "feature"))
            if name == "fleet_status":
                return self.status()
            if name == "fleet_release":
                return self.release(_number(arguments, "issue", required=True))
        except FleetError as error:
            return str(error), True
        return f"unknown tool: {name}", True

    # --- fleet_setup -------------------------------------------------------------------------------------------

    def setup(self, checkout: str | None = None) -> tuple:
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

    # --- fleet_health ------------------------------------------------------------------------------------------

    def health(self) -> tuple:
        rows = []
        whoami, why = None, None
        try:
            whoami = pepfleet.request("GET", "/v1/donor/whoami")
            broker = (True, f"{pepfleet.broker_url()} knows you as {whoami.get('login')}, {a(whoami.get('kind'))}")
        except FleetError as error:
            why = str(error)
            broker = (False, why)
        rows.append(("tailnet", *self._tailnet(whoami, why)))
        rows.append(("broker", *broker))
        checkout = pepfleet.checkout_path()
        rows.append(("versions", *self._versions(checkout)))
        rows.append(("toolchain", *self._toolchain(checkout)))
        docker = docker_answers()
        rows.append(("docker", docker, "docker info answers" if docker else "docker info does not answer: start "
                     "your Docker engine, or run fleet_setup"))
        rows.append(("disk", *self._disk()))
        rows.append(("checkout", *self._clean(checkout)))
        try:
            token = self.store.get("github")
            rows.append(("token", True, f"a read token for {token.get('repository')} mints"))
        except FleetError as error:
            rows.append(("token", False, str(error)))
        lines = [f"{'PASS' if passed else 'FAIL'} {name}: {detail}" for name, passed, detail in rows]
        lines.append("capabilities: " + ("docker" if docker else "none") + " (deploymate is not offered yet)")
        return "\n".join(lines), not all(passed for _, passed, _ in rows)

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

    def _versions(self, checkout: Path) -> tuple:
        pin = pepfleet.read_json(checkout / "_fleet" / "versions.json")
        if not isinstance(pin, dict):
            return False, f"no _fleet/versions.json in {checkout}: run fleet_setup"
        have, problems, notes = [], [], []
        for name in PINNED:
            entry = pin.get(name)
            pinned = entry.get("version") if isinstance(entry, dict) else None
            version = tool_version(name)
            if version is None and name == "codex":
                notes.append("no codex, so a task's Codex review goes back to the fleet")
            elif version != pinned:
                problems.append(f"{name} {version or 'missing'} (pinned {pinned})")
            else:
                have.append(f"{name} {version}")
        if problems:
            return False, "; ".join(problems + notes)
        return True, ", ".join(have) + " as pinned" + "".join(f"; {note}" for note in notes)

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
            capabilities = ["docker"] if docker_answers() else []
            task = pepfleet.request("GET", "/v1/donor/next",
                                    {"capabilities": ",".join(capabilities), "feature": feature})
            issue, title, url = task.get("issue"), task.get("title"), task.get("url")
            if isinstance(issue, bool) or not isinstance(issue, int) or issue < 1:
                raise FleetError(f"the broker named no task: {json.dumps(task)}")
        held = pepfleet.read_claim(issue) is not None  # taken on this machine before, maybe in a session at work
        asked = time.time()  # a release noted before it ended no window the broker's answer names
        try:
            claimed = pepfleet.request("POST", f"/v1/donor/claims/{issue}", {"named": "true" if named else None},
                                       timeout=CLAIM_SECONDS)
        except BrokerError:
            raise
        except FleetError as error:
            raise FleetError(f"{error}. The claim of #{issue} may have landed all the same: take it again with "
                             f"issue {issue}, or run fleet_release with issue {issue}") from None
        # The broker renews a live claim of this donor's instead of making a new one, maybe a session's at work. A
        # broker older than the result field renews one without saying so: a claim this machine held counts as renewed.
        renewed = claimed.get("result") == "renewed" or ("result" not in claimed and held)
        made = {}
        try:
            return self._prepare(checkout, mise, issue, title, url, claimed, asked, renewed, made), False
        except Exception as error:
            why = str(error) if isinstance(error, FleetError) else f"{type(error).__name__}: {error}"
            left = f" The worktree {made['worktree']} stays." if "worktree" in made else ""
            if renewed:
                raise FleetError(f"renewed your claim on #{issue}, then failed: {why}. The claim stays, as it was "
                                 "yours before; take it again, or run fleet_release with issue "
                                 f"{issue}.{left}") from None
            try:
                pepfleet.request("DELETE", f"/v1/donor/claims/{issue}", timeout=pepfleet.RELEASE_SECONDS)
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
                 renewed: bool, made: dict) -> str:
        mine = file_at(pepfleet.key_file(issue))  # the key pair as the broker's answer found it
        session = claimed.get("session")
        if not is_uuid(session):
            raise FleetError("the broker's claim answer names no claim session, so the task skill could not take the "
                             "claim: the broker is older than this plugin; ask a fleet operator to update it")
        base = claimed.get("base_branch", "main")  # a broker older than the base branch field
        if not isinstance(base, str) or not base or \
                git(checkout, "check-ref-format", f"refs/heads/{base}", check=False).returncode:
            raise FleetError(f"the broker's claim answer names no base branch git takes: {base!r}")
        if not isinstance(title, str) or not title:
            title, url = self._issue(issue)
        git(checkout, "fetch", "--prune", "--quiet", "origin")
        self._fast_forward(checkout)
        if git(checkout, "rev-parse", "--verify", "-q", f"refs/remotes/origin/{base}^{{commit}}",
               check=False).returncode:
            raise FleetError(f"origin has no branch {base}, the issue's base branch")
        branch, start, worktree = plan_worktree(checkout, issue, title, base)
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
        # The broker pushes the claim's branch only, so a global push.followTags would fail every push on a tag.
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
                                      "claimed_at": claimed_at})
                pepfleet.renew_due(issue, time.time() + pepfleet.RENEW_EVERY)
            elif pepfleet.read_claim(issue) is None:
                if file_at(key) == mine:
                    pepfleet.delete_claim(issue)  # the renew time the lock made and the key pair, as fleet_release does
                else:  # a take of a new claim made its key pair since, and writes its record once this lock is free
                    pepfleet.renew_file(issue).unlink(missing_ok=True)
        head = [f"claimed #{issue}: {title}" + (f" ({url})" if url else ""),
                f"worktree: {worktree} on {branch}, from {start}",
                "toolchain: mise install done in the worktree"]
        if released is not None:
            self.store.forget(issue)
            return "\n".join([*head, f"released: #{issue} was released at {released}, while its worktree was being "
                                     "made, so this machine does not renew the claim. The worktree stays; to work on "
                                     f"the task, take it again with issue {issue}."])
        return "\n".join([
            *head,
            f"pushes: `git push origin {branch}` goes through the broker; `--force-with-lease` forces",
            f"SSH key: {key}",
            "",
            f"Start Claude Code in {worktree} and say: {PROMPT.format(issue=issue, session=session)}",
        ])

    def _issue(self, issue: int) -> tuple:
        """The issue's title and URL from GitHub, with the claim's token."""
        token = self.store.get("github", issue)
        repository = token.get("repository")
        if not isinstance(repository, str) or not REPOSITORY.fullmatch(repository):
            raise FleetError(f"the broker's token names no repository: {repository!r}")
        headers = {"Authorization": f"Bearer {token['token']}", "Accept": "application/vnd.github+json",
                   "User-Agent": "pep-fleet"}
        try:
            status, raw = pepfleet.http("GET", f"{pepfleet.github_api()}/repos/{repository}/issues/{issue}",
                                        headers=headers, timeout=30, proxies=True)
        except (OSError, ValueError) as error:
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

    # --- fleet_status and fleet_release ------------------------------------------------------------------------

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

    def release(self, issue: int) -> tuple:
        record = pepfleet.read_claim(issue) or {}
        answer = {}
        try:
            answer = pepfleet.request("DELETE", f"/v1/donor/claims/{issue}", timeout=pepfleet.RELEASE_SECONDS)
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
        if record.get("worktree"):
            lines.append(f"the worktree {record['worktree']} stays: remove it with `git worktree remove` once you "
                         "no longer need it")
        return "\n".join(lines), False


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


def docker_answers(extra_path=()) -> bool:
    return run(["docker", "info"], timeout=30, extra_path=extra_path or brew_bins()).returncode == 0


def tool_version(name: str) -> str | None:
    """The version `<name> --version` prints, None when the command is missing, "unreadable" when it prints none."""
    binary = pepfleet.which(name, (os.path.join(str(Path.home()), ".local", "bin"), *brew_bins()))
    if binary is None:
        return None
    result = run([binary, "--version"], timeout=30)
    match = VERSION.search(result.stdout) if result.returncode == 0 else None
    return match.group(0) if match else "unreadable"
