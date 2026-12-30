"""What the pep-fleet plugin's MCP server, hooks, git helpers and shims share.

The state lives in ${XDG_STATE_HOME:-~/.local/state}/pep-fleet/, mode 0700:

    broker                  the broker's base URL, as found last
    config.json             the checkout fleet_setup cloned or found, and the donor's own reference checkouts it
                            recorded, {repo: path} under references
    claims/<n>.json         a claim this machine holds: issue, branch, worktree, key, checkout, taken_at,
                            claimed_at, the claim's session and its base branch, and opened, the claimed_at of the
                            window when a take on this machine opened it
    claims/<n>.renew        its mtime is when the hook renews the claim next
    keys/<n>, keys/<n>.pub  the claim's SSH key pair
    run/<pid>.sock          the token socket of a running MCP server
    usage.json              each claim window's usage report state, which outlives the claim (usage.py)
    usage.lock              held while usage.json is written
    report.lock             held while a usage report is sent

Tokens are never written down: each MCP server holds its own in memory and answers them over its socket.

Runs on the macOS system Python 3.9.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import fcntl
import http.client as httpclient
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
BIN = PLUGIN_ROOT / "bin"

BROKER_PORT = 8431
# Every donor route of the broker refuses a request without this header, which a web page's simple request cannot
# carry, so a page open on this Mac cannot act as you.
DONOR_MARKER = {"X-Fleet-Donor": "1"}
FLEET_TAG = "tag:fleet"
PROBE_SECONDS = 3
REQUEST_SECONDS = 60
# A claim release: the broker deletes the claim's DeployMate envs before it answers, which can take 300 s.
RELEASE_SECONDS = 300
TOKEN_SECONDS = 90
# An answer a server sends when it could not reach GitHub or its own backend this time, which a request sent again
# may get past.
RETRY_STATUSES = (502, 503, 504)
# Seconds before each retry of such an answer: four attempts in all.
RETRY_WAITS = (1, 2, 4)
# The CLI inside the macOS app, for a machine whose PATH has no tailscale.
TAILSCALE_APP_CLI = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
# The lease of a claim lasts four hours; the hook renews it once two of them are left, as the fleet's hook does.
RENEW_EVERY = 2 * 3600
NO_SERVER = ("no pep-fleet MCP server runs on this machine: start a Claude Code session with the pep-fleet plugin, "
             "which starts one")
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")  # a commit id, SHA-1 or SHA-256
BUNDLE_SECONDS = 600

_broker = None  # this process's broker URL, once found


class FleetError(Exception):
    """A failure, in one line for the developer."""


class Dropped(ConnectionError):
    """The connection closed while a request went out or before its answer came, and no answer came."""


class BrokerError(FleetError):
    """An answer of the broker outside 2xx, with its status, its error text and the seconds its Retry-After names, None
    without one."""

    def __init__(self, status: int, message: str, retry_after: int | None = None):
        super().__init__(f"{message} (HTTP {status})")
        self.status = status
        self.message = message
        self.retry_after = retry_after


# --- state ---------------------------------------------------------------------------------------------------

def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or ""
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), ".local", "state")
    path = Path(base) / "pep-fleet"
    for sub in ("claims", "keys", "run"):
        (path / sub).mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def write_json(path: Path, value) -> None:
    """Write a JSON file readable by its owner only, whole or not at all."""
    temp = path.with_name(f".{path.name}.{os.getpid()}")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")
    os.replace(temp, path)


def read_json(path: Path):
    try:
        with open(path) as stream:
            return json.load(stream)
    except (OSError, ValueError):
        return None


def config() -> dict:
    value = read_json(state_dir() / "config.json")
    return value if isinstance(value, dict) else {}


def save_config(**values) -> None:
    write_json(state_dir() / "config.json", {**config(), **values})


def checkout_path(given: str | None = None) -> Path:
    """The vinculum checkout: the argument, else PEP_FLEET_CHECKOUT, else the one setup recorded, else ~/repos/vinculum."""
    path = given or os.environ.get("PEP_FLEET_CHECKOUT") or config().get("checkout") or "~/repos/vinculum"
    return Path(os.path.expanduser(path)).absolute()


def claude_dir() -> Path:
    """Claude Code's config folder: CLAUDE_CONFIG_DIR where it is set, else ~/.claude."""
    return Path(os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"))


def plugins_dir() -> Path:
    """Claude Code's plugins root, which holds its plugin cache and installed_plugins.json: CLAUDE_CODE_PLUGIN_CACHE_DIR
    where it is set, else plugins in its config folder."""
    folder = os.environ.get("CLAUDE_CODE_PLUGIN_CACHE_DIR")
    return Path(os.path.expanduser(folder)) if folder else claude_dir() / "plugins"


def plugin_version() -> str:
    """The version of the plugin folder this process runs from."""
    manifest = read_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json") or {}
    return manifest.get("version", "0")


def claim_file(n: int) -> Path:
    return state_dir() / "claims" / f"{n}.json"


def renew_file(n: int) -> Path:
    return state_dir() / "claims" / f"{n}.renew"


def key_file(n: int) -> Path:
    return state_dir() / "keys" / str(n)


def read_claim(n: int) -> dict | None:
    value = read_json(claim_file(n))
    return value if isinstance(value, dict) else None


def write_claim(record: dict) -> None:
    write_json(claim_file(record["issue"]), record)


def claims() -> list:
    records = []
    for path in (state_dir() / "claims").glob("*.json"):
        record = read_json(path)
        if isinstance(record, dict) and isinstance(record.get("issue"), int):
            records.append(record)
    return sorted(records, key=lambda record: record["issue"])


def renew_due(n: int, at: float) -> None:
    """Set when the hook renews claim n next."""
    path = renew_file(n)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    os.close(fd)
    os.utime(path, (at, at))


@contextlib.contextmanager
def renew_lock(n: int, create: bool = False):
    """Hold the lock the hook holds on claim n's renew time while it renews, once a renewal in flight is done. A
    claim without a renew time has no renewal to wait for, and no lock is held unless create makes the renew time,
    due at once. The lock belongs to the open file, so a second renew_lock in a process that holds one waits forever."""
    try:
        lock = os.open(renew_file(n), os.O_RDONLY | (os.O_CREAT if create else 0), 0o600)
    except FileNotFoundError:
        yield
        return
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock)


def forget_claim(n: int) -> list:
    """Delete the claim's record, its renew time and its key pair; the paths deleted. It waits for a renewal in
    flight, so that renewal writes no record back after the deletion."""
    with renew_lock(n):
        return delete_claim(n)


def delete_claim(n: int) -> list:
    """forget_claim for a caller that holds the renew lock."""
    key = key_file(n)
    gone = []
    for path in (claim_file(n), renew_file(n), key, key.with_name(key.name + ".pub")):
        try:
            path.unlink()
            gone.append(path)
        except FileNotFoundError:
            pass
    return gone


def within(directory: str, root: str) -> bool:
    """Whether directory is root or lies under it, symlinks resolved."""
    here, root = os.path.realpath(directory), os.path.realpath(root)
    return here == root or here.startswith(root + os.sep)


def claim_for(directory: str) -> dict | None:
    """The claim whose worktree, at the path its record names, holds the directory."""
    for record in claims():
        worktree = record.get("worktree")
        if isinstance(worktree, str) and within(directory, worktree):
            return record
    return None


# origin's push URL in a claim's worktree, which fleet_take_task writes to the worktree's own config.
PUSH_URL = re.compile(r"pepfleet::([0-9]+)")


def claim_at(directory: str) -> int | None:
    """The issue of the claim this machine holds whose worktree holds the directory: by the path the claim's record
    names, else by origin's push URL pepfleet::<n>, which stays in the worktree's config when `git worktree move`
    takes it elsewhere. None outside both; OSError when git cannot read the directory's config."""
    # The path also finds a repository nested in the worktree and a worktree whose push URL was changed by hand.
    record = claim_for(directory)
    if record is not None:
        return record["issue"]
    held = {claim["issue"] for claim in claims()}
    if not held:
        return None
    listed = run(["git", "config", "--get-all", "remote.origin.pushurl"], cwd=directory, timeout=20)
    if listed.returncode not in (0, 1):  # 1: no push URL, also outside a git repository
        raise OSError(failure(listed))
    for url in listed.stdout.split():
        found = PUSH_URL.fullmatch(url)
        if found and int(found[1]) in held:
            return int(found[1])
    return None


# --- processes -------------------------------------------------------------------------------------------------

def tool_env(extra_path=(), extra_env=None) -> dict:
    """The environment of the plugin's subprocesses: bin/ first on PATH, so git finds the credential and remote
    helpers, and no prompt, so a missing credential fails instead of waiting. A None in extra_env drops that
    variable."""
    env = dict(os.environ)
    parts = [str(BIN), *[part for part in env.get("PATH", "").split(os.pathsep) if part], *extra_path]
    env["PATH"] = os.pathsep.join(parts)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.update(extra_env or {})
    return {name: value for name, value in env.items() if value is not None}


def which(command: str, extra_path=()) -> str | None:
    return shutil.which(command, path=tool_env(extra_path)["PATH"])


def run(argv, cwd=None, timeout=None, extra_path=(), extra_env=None) -> subprocess.CompletedProcess:
    """Run a command and capture its output. A missing command exits 127, a timeout 124. The command runs in a
    session of its own, so an installer that wants a password fails instead of prompting on the terminal of the
    Claude Code session."""
    env = tool_env(extra_path, extra_env)
    executable = argv[0] if os.sep in argv[0] else shutil.which(argv[0], path=env["PATH"])
    if executable is None:
        return subprocess.CompletedProcess(argv, 127, "", f"{argv[0]} is not installed")
    try:
        return subprocess.run([executable, *argv[1:]], cwd=cwd, env=env, timeout=timeout, capture_output=True,
                              text=True, errors="replace", start_new_session=True, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 124, "", f"{argv[0]} ran past {timeout} s")
    except OSError as error:
        return subprocess.CompletedProcess(argv, 126, "", f"{argv[0]} did not start: {error.strerror or error}")


def last_line(*texts: str) -> str:
    for text in texts:
        lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
        if lines:
            return lines[-1]
    return ""


def failure(result: subprocess.CompletedProcess) -> str:
    """Why a command failed, in one line."""
    command = " ".join(str(part) for part in result.args[:3])
    why = last_line(result.stderr, result.stdout)
    return f"{command} exited {result.returncode}" + (f": {why}" if why else "")


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


# --- time ------------------------------------------------------------------------------------------------------

_TIME = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)")


def parse_time(text) -> float:
    """Seconds since the epoch of an RFC 3339 time, as Go and GitHub write it: Python 3.9's fromisoformat takes
    neither a Z nor nine digits of a second."""
    match = _TIME.fullmatch(text) if isinstance(text, str) else None
    if not match:
        raise ValueError(f"not an RFC 3339 time: {text!r}")
    fraction = (match[2] or "").ljust(6, "0")[:6]
    zone = "+00:00" if match[3] == "Z" else match[3]
    return datetime.fromisoformat(f"{match[1]}.{fraction}{zone}").timestamp()


def stamp(seconds: float) -> str:
    """An RFC 3339 time in UTC in whole seconds, as the broker writes them."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


# --- tailscale and the broker ----------------------------------------------------------------------------------

def tailscale_cli(extra_path=()) -> str | None:
    found = which("tailscale", extra_path)
    if found:
        return found
    return TAILSCALE_APP_CLI if os.access(TAILSCALE_APP_CLI, os.X_OK) else None


def tailscale_status(extra_path=()) -> dict:
    cli = tailscale_cli(extra_path)
    if cli is None:
        raise FleetError("Tailscale is not installed: run fleet_setup")
    # The app's binary opens the app instead unless it sees a terminal's variables or this one.
    result = run([cli, "status", "--json"], timeout=20, extra_path=extra_path, extra_env={"TAILSCALE_BE_CLI": "1"})
    try:
        status = json.loads(result.stdout)
    except ValueError:
        raise FleetError(f"tailscale status --json printed no status: {failure(result)}") from None
    if not isinstance(status, dict):
        raise FleetError("tailscale status --json printed no status")
    return status


def tailnet_login(status: dict) -> str | None:
    """The login this machine joined the tailnet with."""
    user = (status.get("Self") or {}).get("UserID")
    entry = (status.get("User") or {}).get(str(user)) or {}
    login = entry.get("LoginName")
    return login if isinstance(login, str) and login else None


def machine_label(status: dict) -> str | None:
    """This machine's name on the tailnet as the broker names a machine, the first label of its MagicDNS name, in
    lower case: "mac-one" for "Mac-One.example.ts.net.". None where the status names no MagicDNS name."""
    own = status.get("Self")
    name = own.get("DNSName") if isinstance(own, dict) else None
    label = name.split(".", 1)[0].lower() if isinstance(name, str) else ""
    return label or None


def tagged_peers(status: dict, tag: str) -> list:
    """(host name, IPv4 address) of each peer of a tailscale status that is online and carries the tag."""
    found = []
    for peer in (status.get("Peer") or {}).values():
        if not (isinstance(peer, dict) and peer.get("Online") and tag in (peer.get("Tags") or [])):
            continue
        ipv4 = next((ip for ip in peer.get("TailscaleIPs") or [] if isinstance(ip, str) and "." in ip), None)
        if ipv4:
            found.append((str(peer.get("HostName") or ipv4), ipv4))
    return found


def retry_after_seconds(headers) -> int | None:
    """The whole seconds an answer's Retry-After names; None without one or for any other value, such as a date."""
    value = headers.get("Retry-After", "").strip()
    return int(value) if re.fullmatch(r"[0-9]{1,6}", value) else None


def http(method: str, url: str, body: bytes | None = None, headers=None, timeout: float = REQUEST_SECONDS,
         proxies: bool = False):
    """(status, body, retry_after) of an HTTP request: URLError when no connection is made, Dropped when the connection
    closes without an answer. The broker is on the tailnet, so its requests bypass any proxy."""
    if proxies:
        request = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
        try:
            with urllib.request.build_opener().open(request, timeout=timeout) as response:
                return response.status, response.read(), retry_after_seconds(response.headers)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read(), retry_after_seconds(error.headers)
    parts = urllib.parse.urlsplit(url)
    kind = httpclient.HTTPSConnection if parts.scheme == "https" else httpclient.HTTPConnection
    connection = kind(parts.hostname, parts.port, timeout=timeout)
    try:
        try:
            connection.connect()
        except OSError as error:
            raise urllib.error.URLError(error) from None
        target = urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))
        broke = None
        try:
            connection.request(method, target, body=body, headers=dict(headers or {}))
        except (BrokenPipeError, ConnectionResetError) as error:
            # The broker refuses a body it has not read whole, a bundle too large, with an answer before it closes:
            # that answer is the reason, the broken pipe is not.
            broke = error
        try:
            response = connection.getresponse()
            retry_after = retry_after_seconds(response.headers)
            try:
                raw = response.read()
            except (OSError, httpclient.HTTPException):
                if not retry_after or 200 <= response.status < 300:
                    raise
                raw = b""  # a refusal cut off after its headers has named its wait
            return response.status, raw, retry_after
        except (ConnectionError, httpclient.HTTPException) as error:
            raise Dropped(str(broke or error)) from None
    finally:
        connection.close()


def json_or_none(raw: bytes):
    try:
        return json.loads(raw.decode("utf-8") or "null")
    except (UnicodeDecodeError, ValueError):
        return None


def whoami_at(base: str):
    """The whoami answer of the broker at base, or an error dict when something answered but not as the broker."""
    try:
        status, raw, _ = http("GET", base + "/v1/donor/whoami", headers=DONOR_MARKER, timeout=PROBE_SECONDS)
    except (OSError, ValueError):
        return None
    answer = json_or_none(raw)
    if status == 200 and isinstance(answer, dict) and isinstance(answer.get("login"), str):
        return answer
    if isinstance(answer, dict) and isinstance(answer.get("error"), str):
        return {"error": answer["error"], "status": status}
    return None


def discover(extra_path=()) -> str:
    """The broker's base URL: the peer online, tagged FLEET_TAG, whose broker port answers whoami first."""
    bases = [f"http://{ipv4}:{BROKER_PORT}" for _, ipv4 in tagged_peers(tailscale_status(extra_path), FLEET_TAG)]
    if not bases:
        raise FleetError(f"no peer tagged {FLEET_TAG} is online on the tailnet, so no broker can answer: is "
                         "Tailscale logged in with your company login?")
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=min(16, len(bases)))
    refusals = []
    try:
        futures = {pool.submit(whoami_at, base): base for base in bases}
        for future in concurrent.futures.as_completed(futures):
            answer = future.result()
            if answer and "login" in answer:
                return futures[future]
            if answer:
                refusals.append(f"{futures[future]} answers HTTP {answer['status']}: {answer['error']}")
    finally:
        pool.shutdown(wait=False)
    if refusals:
        raise FleetError("the broker refuses this machine: " + "; ".join(refusals))
    raise FleetError(f"none of the {len(bases)} {FLEET_TAG} peers online answers whoami on port {BROKER_PORT}: "
                     "the broker is down, or the tailnet does not admit this machine to it")


def broker_url(refresh: bool = False) -> str:
    """PEP_FLEET_BROKER, else the URL found last while it answers, else a new search of the tailnet."""
    global _broker
    override = os.environ.get("PEP_FLEET_BROKER")
    if override:
        return override.rstrip("/")
    cache = state_dir() / "broker"
    if not refresh:
        if _broker:
            return _broker
        try:
            cached = cache.read_text().strip()
        except OSError:
            cached = ""
        if cached:
            _broker = cached
            return cached
    found = discover()
    temp = cache.with_name(f".broker.{os.getpid()}")
    temp.write_text(found + "\n")
    os.replace(temp, cache)
    _broker = found
    return found


def resend(send, statuses: list | None = None, retry: bool = True) -> tuple:
    """The (status, body, retry_after) send() returns. With retry it is called again after an answer of RETRY_STATUSES
    up to three times, after the waits of RETRY_WAITS; an answer that names a wait of its own is returned at once.
    statuses, a list, gets the status of each answer. An exception of send() ends it."""
    statuses = [] if statuses is None else statuses
    status, raw, retry_after = send()
    statuses.append(status)
    for wait in RETRY_WAITS if retry else ():
        if status not in RETRY_STATUSES or retry_after:
            break
        time.sleep(wait)
        status, raw, retry_after = send()
        statuses.append(status)
    return status, raw, retry_after


def request(method: str, path: str, query=None, body: bytes | None = None, content_type: str | None = None,
            timeout: float = REQUEST_SECONDS, retry: bool | None = None, statuses: list | None = None) -> dict:
    """The broker's JSON answer to a donor route. BrokerError for an answer outside 2xx, FleetError when no broker
    answers. A URL from an earlier search that no longer connects is searched for once more.

    With retry, a 502, 503 or 504 answer that names no wait is asked again up to three times (resend); no 4xx is.
    retry is true for a GET unless the caller says otherwise. A POST, PUT or DELETE opts in only where the broker makes
    the route idempotent, as it does a claim's take and its release. statuses, a list, gets the status of each
    answer."""
    query = {key: value for key, value in (query or {}).items() if value is not None}
    headers = {"Accept": "application/json", **DONOR_MARKER}
    if content_type:
        headers["Content-Type"] = content_type
    target = path + ("?" + urllib.parse.urlencode(query) if query else "")

    def send() -> tuple:
        for attempt in (0, 1):
            base = broker_url(refresh=attempt == 1)
            try:
                return http(method, base + target, body, headers, timeout)
            except urllib.error.URLError as error:  # no connection; a read that timed out is no URLError
                if attempt == 0 and not os.environ.get("PEP_FLEET_BROKER"):
                    continue
                raise FleetError(f"the broker at {base} does not answer: {error.reason}") from None
            except Dropped:
                size = f" to a request of {len(body) / 2 ** 20:.1f} MiB" if body and len(body) >= 2 ** 20 else ""
                raise FleetError(f"the broker at {base} closed the connection without an answer{size}") from None
            except OSError as error:
                raise FleetError(f"the broker at {base} did not answer in time: {error}") from None

    status, raw, retry_after = resend(send, statuses, method == "GET" if retry is None else retry)
    answer = json_or_none(raw)
    if not 200 <= status < 300:
        if isinstance(answer, dict) and isinstance(answer.get("error"), str):
            raise BrokerError(status, answer["error"], retry_after)
        raise BrokerError(status, raw[:200].decode("utf-8", "replace").strip() or "no error text", retry_after)
    return answer if isinstance(answer, dict) else {}


def git_base() -> str:
    """Where the repository the token answer names is cloned from; PEP_FLEET_GIT_BASE is for tests."""
    return (os.environ.get("PEP_FLEET_GIT_BASE") or "https://github.com").rstrip("/")


def github_api() -> str:
    return (os.environ.get("PEP_FLEET_GITHUB_API") or "https://api.github.com").rstrip("/")


def repository_url(repository: str) -> str:
    return f"{git_base()}/{repository}.git"


GITHUB_SSH = re.compile(r"(?:ssh://)?git@github\.com[:/](.+)")


def is_clone_of(origin: str, repository: str) -> bool:
    """Whether an origin URL names the repository: its HTTPS URL, or GitHub's SSH URL, with or without .git."""
    def bare(url: str) -> str:
        url = url.rstrip("/")
        return url[:-len(".git")] if url.endswith(".git") else url

    ssh = GITHUB_SSH.fullmatch(origin.strip())
    if ssh:
        return bare(ssh.group(1)).lower() == repository.lower()
    return bare(origin.strip()) == bare(repository_url(repository))


# --- a bundle of a claim's branch or its tooling/<n>, as a push and a pre-flight send it ------------------------

def git_at(cwd: str | None, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    """git in cwd, or in this process's directory for None, as git runs a remote helper with GIT_DIR set."""
    result = run(["git", *args], cwd=cwd, timeout=BUNDLE_SECONDS)
    if check and result.returncode:
        raise FleetError(failure(result))
    return result


def github_heads(issue: int, repository: str, cwd: str | None = None) -> dict:
    """GitHub's main, the issue's branches <n>-* and its tooling/<n>, {ref: sha}, listed with the broker's read
    token."""
    url = repository_url(repository)
    base = git_base()
    listed = git_at(cwd, "-c", f"credential.{base}.helper=", "-c", f"credential.{base}.helper=pepfleet",
                    "ls-remote", "--heads", url, "refs/heads/main", f"refs/heads/{issue}-*",
                    f"refs/heads/tooling/{issue}")
    remote = {}
    for line in listed.stdout.splitlines():
        sha, _, ref = line.partition("\t")
        if SHA.fullmatch(sha) and ref:
            remote[ref] = sha
    return remote


def bundle_exclusions(ref: str, sha: str, remote: dict, cwd: str | None = None) -> tuple:
    """The commits a bundle of ref at sha, and a push's LFS objects, leave out: what GitHub has of the branch and of
    main, by github_heads' remote. The second item says whether GitHub has the tip itself."""
    exclude = []
    known = git_at(cwd, "rev-parse", "--verify", "-q", "refs/remotes/origin/main", check=False).stdout.strip()
    for candidate in (remote.get(ref), remote.get("refs/heads/main"), known):
        if candidate and candidate not in exclude and \
                git_at(cwd, "cat-file", "-e", f"{candidate}^{{commit}}", check=False).returncode == 0:
            exclude.append(candidate)
    if sha in exclude:
        # GitHub has the tip already, as for a new branch at main's tip: the commit itself goes. Leaving the tip out
        # instead would bundle the whole history, which the broker refuses.
        return git_at(cwd, "rev-parse", f"{sha}^@").stdout.split(), True
    return exclude, False


def make_bundle(ref: str, exclude: list, cwd: str | None = None) -> bytes:
    """A bundle of ref alone, without the excluded commits."""
    handle, path = tempfile.mkstemp(prefix="pep-fleet-", suffix=".bundle")
    os.close(handle)
    try:
        made = git_at(cwd, "bundle", "create", "-q", path, ref, *[f"^{commit}" for commit in exclude], check=False)
        if made.returncode:
            raise FleetError(f"no bundle of {ref}: {failure(made)}")
        with open(path, "rb") as stream:
            return stream.read()
    finally:
        os.unlink(path)


def bundle_tip(bundle: bytes, ref: str) -> str | None:
    """The commit a bundle's header names for ref."""
    for line in bundle.split(b"\n\n", 1)[0].decode("utf-8", "replace").splitlines()[1:]:
        sha, _, name = line.partition(" ")
        if name == ref and SHA.fullmatch(sha):
            return sha
    return None


# --- the token socket's client ---------------------------------------------------------------------------------

def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def ask_token(kind: str, issue: int | None = None) -> dict:
    """A token from a running MCP server, {"token", "expires_at", "repository"}, the newest server first."""
    message = {"kind": kind}
    if issue is not None:
        message["issue"] = issue
    line = (json.dumps(message) + "\n").encode()
    sockets = sorted((state_dir() / "run").glob("*.sock"), key=_mtime, reverse=True)
    for path in sockets:
        if not path.stem.isdigit() or not alive(int(path.stem)):
            continue
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(TOKEN_SECONDS)
                connection.connect(str(path))
                connection.sendall(line)
                answer = json_or_none(_read_line(connection))
        except OSError:
            continue
        if not isinstance(answer, dict):
            continue
        if isinstance(answer.get("error"), str):
            raise FleetError(answer["error"])
        if isinstance(answer.get("token"), str):
            return answer
    raise FleetError(NO_SERVER)


def _read_line(connection: socket.socket) -> bytes:
    data = b""
    while not data.endswith(b"\n") and len(data) < 1 << 16:
        chunk = connection.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


# --- the shims of the checkout's own commands --------------------------------------------------------------------

def common_dir(directory: str) -> str | None:
    """The git directory the repository holding directory shares with its worktrees, symlinks resolved; None
    outside git."""
    result = run(["git", "rev-parse", "--git-common-dir"], cwd=directory, timeout=20)
    return os.path.realpath(os.path.join(directory, result.stdout.strip())) if result.returncode == 0 else None


def tree_command(relative: str, cwd: str) -> str:
    """The path of a command in the vinculum tree, relative to its root: in the git top level of cwd when that holds
    it and is the checkout or one of its worktrees, as a claim's worktree is, else in the worktree of the claim
    DEPLOYMATE_ISSUE names, which the toolchain hook exports in a claim's sessions. Another repository's file of
    that name never runs. FleetError with the reason when neither holds it."""
    top = run(["git", "rev-parse", "--show-toplevel"], cwd=cwd, timeout=20)
    path = os.path.join(top.stdout.strip(), relative)
    if top.returncode == 0 and os.path.isfile(path):
        here = common_dir(cwd)
        if here is not None and here == common_dir(str(checkout_path())):
            return path
    issue = os.environ.get("DEPLOYMATE_ISSUE", "").strip()
    if not issue:
        raise FleetError(f"{cwd} is in no tree of the vinculum checkout that holds {relative}, and "
                         "DEPLOYMATE_ISSUE names no claim")
    record = read_claim(int(issue)) if re.fullmatch(r"[0-9]+", issue) else None
    worktree = record.get("worktree") if record else None
    if not isinstance(worktree, str):
        raise FleetError(f"{cwd} is in no tree of the vinculum checkout that holds {relative}, and this machine "
                         f"holds no claim on DEPLOYMATE_ISSUE={issue}")
    path = os.path.join(worktree, relative)
    if not os.path.isfile(path):
        raise FleetError(f"the worktree of the claim on #{issue}, {worktree}, holds no {relative}")
    return path


def exec_tree_command(name: str, relative: str, argv) -> int:
    """Replace this process with the tree's command (tree_command), given argv's arguments, this process's stdin and
    environment, so its exit code is the caller's. Returns only when it cannot: 1 without the command, 126 when the
    command does not start."""
    try:
        path = tree_command(relative, os.getcwd())
    except (FleetError, OSError) as error:
        print(f"{name}: the pep-fleet shim has no {relative} to run: {error}", file=sys.stderr)
        return 1
    try:
        os.execv(path, [path, *argv[1:]])
    except OSError as error:
        print(f"{name}: {path} did not start: {error.strerror or error}", file=sys.stderr)
    return 126
