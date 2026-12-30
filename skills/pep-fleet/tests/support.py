"""What the pep-fleet tests share: a sandbox of temporary directories, fake tools, a fake GitHub repository and a
fake broker on 127.0.0.1.

The sandbox's PATH holds temporary directories only: one of fakes, one with links to the real git, ssh-keygen and
python3. Its git runs without auto-maintenance and without the system's or the user's config.
"""

from __future__ import annotations

import hashlib
import http.server
import importlib.machinery
import importlib.util
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib"
BIN = ROOT / "bin"
HOOK = ROOT / "hooks" / "claim-renew.py"
REMOTE_HELPER = BIN / "git-remote-pepfleet"
TOOLCHAIN_HOOK = ROOT / "hooks" / "toolchain-env.py"
if str(LIB) not in sys.path:
    sys.path.insert(0, str(LIB))

import pepfleet  # noqa: E402
import server  # noqa: E402
import tools  # noqa: E402
import usage  # noqa: E402

REPOSITORY = "acme/vinculum"
LOGIN = "dev@example.com"
CLAUDE = "2.1.334"
CODEX = "0.130.0"
# The toolchain the seeded main pins in .tool-versions.
PINS = {"java": "temurin-25.0.4.1+1.0.LTS", "mvnd": "1.0.6", "node": "26.8.1", "bun": "1.4.0"}
# claim.py's line before the broker's message on a release, with the broker's release time.
RELEASED_AT = "#{n}: the lend broker released the claim at {time}"
# The task skill's `claim.py release` of claim 7, as a session runs it.
RELEASE = "python3 _fleet/github/claim.py release 7 --session s"
# The machine the fake broker names as a pre-flight run's cube, which fleet_preflight's answer leaves out.
CUBE = "runner-a"
# The checkout's note whose "Clone URLs" table names the reference repos' URLs.
REFERENCE_NOTE = Path("_docs", "10 Knowledge", "Architecture", "Reference Repos.md")

# A fake tool: it notes its name, arguments, directory and MISE_YES in calls.log, then acts as its name says.
FAKE = r'''#!{python}
import json, os, sys
ROOT = {root!r}
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(os.path.join(ROOT, "calls.log"), "a") as log:
    log.write(json.dumps([name, *args, os.getcwd(), os.environ.get("MISE_YES")]) + "\n")

def make(path):
    with open(__file__) as source, open(path, "w") as target:
        target.write(source.read())
    os.chmod(path, 0o755)

if name == "brew":
    if os.path.exists(os.path.join(ROOT, "brew-fails")):
        sys.exit("Error: sudo: a terminal is required to read the password")
    if args[:2] == ["install", "--cask"]:
        make(os.path.join(ROOT, "fakes", "tailscale"))
    elif args[:1] == ["install"]:
        for formula in args[1:]:
            make(os.path.join(os.path.dirname(os.path.abspath(__file__)), formula))
elif name == "tailscale":
    try:
        with open(os.path.join(ROOT, "tailscale.json")) as status:
            sys.stdout.write(status.read())
    except FileNotFoundError:
        sys.exit("failed to connect to local tailscaled; it doesn't appear to be running")
elif name == "docker":
    if not os.path.exists(os.path.join(ROOT, "docker-up")):
        sys.exit("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?")
    print("Server Version: 27.0")
elif name == "git-lfs" and args == ["ls-files"]:
    if os.path.exists(os.path.join(ROOT, "lfs-files")):
        with open(os.path.join(ROOT, "lfs-files")) as listed:
            sys.stdout.write(listed.read())
elif name == "git-lfs" and args == ["install", "--local"]:
    import subprocess
    subprocess.run(["git", "config", "filter.lfs.process", "git-lfs filter-process"], check=True)
elif name == "colima":
    open(os.path.join(ROOT, "docker-up"), "w").close()
elif name == "bun":
    # A frozen install fills node_modules/ in its directory; bun-token keeps the feed token bun was given.
    with open(os.path.join(ROOT, "bun-token"), "w") as seen:
        seen.write(os.environ.get("PDX_FEED_TOKEN", ""))
    os.makedirs(os.path.join("node_modules", "left-pad"), exist_ok=True)
    if os.path.exists(os.path.join(ROOT, "bun-fails")):
        sys.exit("error: GET https://feed.example.com/@pdx/core - 401 for " + os.environ.get("PDX_FEED_TOKEN", ""))
elif name == "cp":
    import shutil
    source, target = args[-2:]
    if os.path.exists(os.path.join(ROOT, "cp-fails")):
        os.makedirs(os.path.join(target, "half"))
        sys.exit(f"cp: {target}/half: No space left on device")
    shutil.copytree(source, target, symlinks=True)
elif name in ("claude", "codex"):
    with open(os.path.join(ROOT, "versions", name)) as version:
        print(version.read().strip())
elif name == "mise":
    # Pins from the nearest .tool-versions; an install is a directory mise-installs/<tool>/<version>/bin.
    if os.path.exists(os.path.join(ROOT, "mise-fails")):
        sys.exit("mise ERROR Failed to install core:java@temurin-25.0.4.1+1.0.LTS: HTTP status client error (404 "
                 "Not Found)\nmise ERROR Version: 2026.12.6 macos-arm64 (2026-12-09)\nmise ERROR Run with --verbose "
                 "or MISE_VERBOSE=1 for more information")
    source, here, pins = None, os.getcwd(), []
    while source is None and here != os.path.dirname(here):
        if os.path.isfile(os.path.join(here, ".tool-versions")):
            source = os.path.join(here, ".tool-versions")
            with open(source) as pinned:
                pins = sorted(line.split() for line in pinned if len(line.split()) == 2)
        here = os.path.dirname(here)
    home = lambda tool, version: os.path.join(ROOT, "mise-installs", tool, version)  # noqa: E731
    has = lambda tool, version: os.path.isdir(home(tool, version))  # noqa: E731
    try:
        with open(os.path.join(ROOT, "mise-inactive")) as inactive:
            inactive = inactive.read().split()
    except FileNotFoundError:
        inactive = []
    if args == ["install"]:
        for tool, version in pins:
            os.makedirs(os.path.join(home(tool, version), "bin"), exist_ok=True)
    elif args[:1] == ["ls"]:
        rows = {tool: [{"version": version, "requested_version": version, "install_path": home(tool, version),
                        "source": {"type": ".tool-versions", "path": source},
                        "installed": has(tool, version), "active": has(tool, version) and tool not in inactive}]
                for tool, version in pins}
        rows["npm:prettier"] = [{"version": "3.9.6", "requested_version": "3.9.6",
                                 "install_path": home("npm-prettier", "3.9.6"),
                                 "source": {"type": "mise.toml",
                                            "path": os.path.join(os.environ["HOME"], ".config", "mise", "config.toml")},
                                 "installed": True, "active": True}]
        # As in mise, MISE_<TOOL>_VERSION replaces a config file's request or adds the tool, an alias naming it too.
        for key, version in sorted(os.environ.items()):
            if key.startswith("MISE_") and key.endswith("_VERSION"):
                tool = key[len("MISE_"):-len("_VERSION")].lower()
                tool = {"nodejs": "node"}.get(tool, tool)
                rows[tool] = [{"version": version, "requested_version": version, "install_path": home(tool, version),
                               "source": {"type": "environment", "key": key, "value": version},
                               "installed": has(tool, version), "active": has(tool, version)}]
        print(json.dumps(rows))
    elif args == ["bin-paths"]:
        print("\n".join(os.path.join(home(tool, version), "bin") for tool, version in pins if has(tool, version)))
    elif args == ["env", "--json"]:
        bins = [os.path.join(home(tool, version), "bin") for tool, version in pins if has(tool, version)]
        env = {"PATH": os.pathsep.join([*bins, os.environ.get("PATH", "")])}
        env.update({"JAVA_HOME": home(tool, version) for tool, version in pins if tool == "java" and has(tool, version)})
        try:
            with open(os.path.join(ROOT, "mise-env.json")) as more:
                env.update(json.load(more))
        except FileNotFoundError:
            pass
        print(json.dumps(env))
'''


class Sandbox:
    def __init__(self):
        # Short and under /tmp: a Unix socket's path has room for 104 bytes on macOS.
        self.root = Path(tempfile.mkdtemp(prefix="pf", dir="/tmp")).resolve()
        for sub in ("home", "fakes", "real", "versions", "homebrew/bin", "repos"):
            (self.root / sub).mkdir(parents=True)
        self.fakes = self.root / "fakes"
        self.homebrew = self.root / "homebrew" / "bin"
        self.state = self.root / "s"
        self.checkout = self.root / "repos" / "vinculum"
        real = self.root / "real"
        for name in ("git", "ssh-keygen"):
            found = shutil.which(name)
            if found is None:
                raise unittest.SkipTest(f"{name} is not installed")
            os.symlink(os.path.realpath(found), real / name)
        os.symlink(sys.executable, real / "python3")
        gitconfig = self.root / "gitconfig"
        gitconfig.write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n"
                             "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n[advice]\n\tdetachedHead = false\n")
        (self.root / "versions" / "claude").write_text(f"{CLAUDE} (Claude Code)\n")
        (self.root / "versions" / "codex").write_text(f"codex-cli {CODEX}\n")
        self.env = {
            "HOME": str(self.root / "home"),
            "PATH": os.pathsep.join([str(self.fakes), str(real)]),
            "XDG_STATE_HOME": str(self.state),
            "GIT_CONFIG_GLOBAL": str(gitconfig),
            "GIT_CONFIG_NOSYSTEM": "1",
            "PEP_FLEET_GIT_BASE": "file://" + str(self.root / "github"),
            "PEP_FLEET_CHECKOUT": str(self.checkout),
            "CLAUDE_CONFIG_DIR": str(self.root / "claude"),
            "LC_ALL": "C",
        }
        self.github = self.root / "github" / f"{REPOSITORY}.git"

    def fake(self, *names: str, directory: Path | None = None) -> None:
        for name in names:
            path = (directory or self.fakes) / name
            path.write_text(FAKE.replace("{python}", sys.executable).replace("{root!r}", repr(str(self.root))))
            path.chmod(0o755)

    def mise_home(self, tool: str, version: str) -> Path:
        """Where the fake mise installs a tool."""
        return self.root / "mise-installs" / tool / version

    def mise_installed(self, tool: str, version: str) -> None:
        """A tool installed where the fake mise looks."""
        (self.mise_home(tool, version) / "bin").mkdir(parents=True, exist_ok=True)

    def calls(self) -> list:
        try:
            with open(self.root / "calls.log") as log:
                return [json.loads(line) for line in log]
        except FileNotFoundError:
            return []

    def tailscale(self, login: str = LOGIN, backend: str = "Running", peers: dict | None = None,
                  dns_name: str | None = None) -> None:
        """The status the fake tailscale prints; dns_name is this machine's MagicDNS name, none by default."""
        own = {"UserID": 7, "Online": True, **({"DNSName": dns_name} if dns_name else {})}
        status = {"BackendState": backend, "Self": own, "User": {"7": {"ID": 7, "LoginName": login}},
                  "Peer": peers or {}}
        (self.root / "tailscale.json").write_text(json.dumps(status))

    def docker_up(self) -> None:
        (self.root / "docker-up").touch()

    def env_peer(self, name: str, ipv4: str = "127.0.0.1", online: bool = True, tags=("tag:deploymate",)) -> dict:
        """A peer of the tailscale status, an env VM by default."""
        return {"HostName": name, "Online": online, "Tags": list(tags), "TailscaleIPs": [ipv4, "fd7a:115c:a1e0::1"]}

    def reference_origin(self, name: str) -> Path:
        """A bare repository of one commit that takes partial clones, as a reference repo's origin."""
        seed = self.root / "reference-seeds" / name
        seed.mkdir(parents=True)
        self.git("init", "-q", cwd=seed)
        (seed / "README.md").write_text(f"{name}\n")
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-q", "-m", name, cwd=seed)
        bare = self.root / "reference-origins" / f"{name}.git"
        self.git("clone", "-q", "--bare", str(seed), str(bare))
        self.git("-C", str(bare), "config", "uploadpack.allowFilter", "true")
        return bare

    def reference_note(self, urls: dict, checkout: Path | None = None) -> Path:
        """The checkout's note on the reference repos, with a "Clone URLs" table of the urls."""
        note = (checkout or self.checkout) / REFERENCE_NOTE
        note.parent.mkdir(parents=True, exist_ok=True)
        rows = "".join(f"| `{name}` | {url} |\n" for name, url in urls.items())
        note.write_text("# Reference repos\n\n- `p2` | not a row | outside the table |\n\n## Clone URLs\n\n"
                        f"| Checkout | Clone URL |\n| --- | --- |\n{rows}\n## Later\n\n| `ansible` | elsewhere |\n")
        return note

    def reference_checkouts(self, *names: str) -> None:
        """Reference checkouts present in ~/repos."""
        for name in names:
            self.git("init", "-q", str(Path(self.env["HOME"]) / "repos" / name))

    def git(self, *args: str, cwd: Path | None = None, env: dict | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=cwd, env={**self.env, **(env or {})}, capture_output=True,
                                text=True)
        if result.returncode:
            raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
        return result.stdout.rstrip("\n")

    def make_github(self, files: dict | None = None) -> None:
        """GitHub's repository, bare, with a main of one commit that holds the version pin and the files given."""
        seed = self.root / "seed"
        seed.mkdir()
        self.git("init", "-q", cwd=seed)
        (seed / "_fleet").mkdir()
        (seed / "_fleet" / "versions.json").write_text(json.dumps(
            {"claude": {"version": CLAUDE}, "codex": {"version": CODEX}, "t3": {"version": "0.1.9"}}))
        (seed / "README.md").write_text("vinculum\n")
        (seed / ".tool-versions").write_text("".join(f"{tool} {version}\n" for tool, version in PINS.items()))
        for name, text in (files or {}).items():
            (seed / name).parent.mkdir(parents=True, exist_ok=True)
            (seed / name).write_text(text)
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-q", "-m", "seed", cwd=seed)
        self.github.parent.mkdir(parents=True)
        self.git("clone", "-q", "--bare", str(seed), str(self.github))

    def github_branch(self, branch: str, files: dict) -> str:
        """A branch on GitHub, one commit on top of main; its sha."""
        seed = self.root / "seed"
        self.git("checkout", "-q", "-b", branch, "main", cwd=seed)
        for name, text in files.items():
            (seed / name).parent.mkdir(parents=True, exist_ok=True)
            (seed / name).write_text(text)
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-q", "-m", branch, cwd=seed)
        self.git("checkout", "-q", "main", cwd=seed)
        self.git("-C", str(self.github), "fetch", "-q", str(seed), f"refs/heads/{branch}:refs/heads/{branch}")
        return self.git("-C", str(self.github), "rev-parse", f"refs/heads/{branch}")

    def clone(self) -> None:
        self.git("clone", "-q", "file://" + str(self.github), str(self.checkout))

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


def rfc3339(seconds: float) -> str:
    moment = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return moment.strftime("%Y-%m-%dT%H:%M:%S") + ".123456789Z"


def stamp(seconds: float) -> str:
    """A time as the broker writes claimed_at: RFC 3339 in UTC, whole seconds."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(seconds))


USAGE_FIELDS = {"claimed_at", "sessions", "first_message_at", "last_message_at", "models"}
MODEL_FIELDS = {"input", "output", "cache_read", "cache_write_5m", "cache_write_1h"}
# The broker's usageModel.
MODEL = re.compile(r"claude-[a-z0-9][a-z0-9.-]{0,56}")
# The slug of a claim's branch refs/heads/<n>-<slug>, as the broker's claimBranch takes it.
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def load_script(path: Path):
    """A script imported as a module, for a test that calls its functions. The source loader is named, as a script in
    bin/ has no .py suffix to choose one by."""
    loader = importlib.machinery.SourceFileLoader(path.stem.replace("-", "_"), str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def run_hook(event) -> subprocess.CompletedProcess:
    """hooks/claim-renew.py run on a hook event: a dict, or its stdin as is."""
    data = event if isinstance(event, str) else json.dumps(event)
    return subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, text=True, timeout=60)


def session_of(n: int) -> str:
    """The claim session the fake broker names for issue n, a UUID as the broker's."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"donor-dev/{REPOSITORY}#{n}"))


class FakeBroker:
    """The broker's donor routes and GitHub's issue route, on 127.0.0.1. Pushes land in the sandbox's GitHub.

    bases names an issue's base branch, main otherwise; omit names the fields a claim answer leaves out, as an older
    broker's does. max_bundle refuses a larger push as lend-broker does, with its answer and then a reset
    connection; drop_push closes a push's connection without an answer. A donor route refuses a request without the
    donor marker, as lend-broker does. fail gives a route the statuses its next requests answer with, one each,
    before it answers as itself again, a (status, value) with that value as its Retry-After; with land, each of those
    requests acts before its failure answer. A kind=ado token comes for a live claim's issue, as from lend-broker; with
    ado False, as from a broker without Azure DevOps tokens, only kind=github does. A push and a pre-flight's start
    take a bundle of one ref, the claim's branch or its tooling/<n>, as the broker's bundleHead does. Each read of a
    run moves it on to the next of run_states, the last one held; a failed run's or an error's record holds
    run_tail."""

    RELEASED = "#{n}: released. A fleet host takes the task over from its checkpoint"
    NO_REF = "#{n}: there is no claim ref, nothing to release"

    def __init__(self, box: Sandbox):
        self.box = box
        self.requests = []
        self.whoami = {"login": LOGIN, "handle": "dev", "host": "donor-dev", "kind": "lender",
                       "named_kind": "team developer"}
        self.next = {"issue": 42, "title": "Make the thing work", "url": "https://example.com/issues/42",
                     "kind": "lender", "base_branch": "main"}
        self.envs = []  # the donor's envs GET /v1/donor/envs lists
        self.titles = {7: "PEP: Ä tidy-up of the Dienste popup, which stays closed when the Planblatt reloads"}
        self.bases = {}
        self.omit = set()
        self.claims = set()
        # The broker's claim windows: per issue the claimed_at of each, the live claim's last. claimed_at names the
        # next window's start, now when None; keeps_windows False answers claimed_at null, as before the broker kept
        # them.
        self.windows = {}
        self.claimed_at = None
        self.keeps_windows = True
        # The machine a claim answer says the live window was opened from: null as for a window opened before the
        # broker kept it; omit "claimed_from" for a broker without the field.
        self.claimed_from = None
        self.lease = None  # the lease's end claim.py's line names; four hours from now when None
        self.no_ref = set()  # issues whose claim ref a release deleted: claim.py finds nothing to release again
        self.reports = []  # (issue, body) of each usage report taken
        self.hold = {}  # (method, path) -> an Event the answer waits for
        self.refuse = {}
        self.fail = {}  # (method, path) -> a list of the statuses, or (status, Retry-After), its next answers take
        self.land = False
        self.pushes = []
        self.max_bundle = None
        self.drop_push = False
        self.minted = 0
        self.ado = True
        self.runs = {}  # sha -> the record of the claim's pre-flight run of the commit, with the states still to come
        self.run_states = ["passed"]
        self.run_tail = "preflight: frontend-tests FAILED in 31 s\npreflight: red: frontend-tests, in 412 s"
        self.preflights = []  # the heads and prerequisites of each start's bundle
        self.lock = threading.Lock()
        broker = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                broker.handle(self, "GET")

            def do_POST(self):
                broker.handle(self, "POST")

            def do_PUT(self):
                broker.handle(self, "PUT")

            def do_DELETE(self):
                broker.handle(self, "DELETE")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def seen(self, method: str | None = None, path: str | None = None) -> list:
        with self.lock:
            return [entry for entry in self.requests
                    if (method is None or entry["method"] == method) and (path is None or entry["path"] == path)]

    def handle(self, handler, method: str) -> None:
        parsed = urllib.parse.urlsplit(handler.path)
        query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
        length = int(handler.headers.get("Content-Length") or 0)
        entry = {"method": method, "path": parsed.path, "query": query, "length": length,
                 "authorization": handler.headers.get("Authorization"),
                 "content_type": handler.headers.get("Content-Type"),
                 "marker": handler.headers.get_all("X-Fleet-Donor")}
        with self.lock:
            self.requests.append(entry)
        if (method, parsed.path) in self.hold:
            self.hold[(method, parsed.path)].wait(30)
        if (method, parsed.path) == ("POST", "/v1/donor/push") and \
                (self.drop_push or (self.max_bundle is not None and length > self.max_bundle)):
            self.cut(handler, length)
            return
        body = handler.rfile.read(length) if length else b""
        entry["body"] = body
        if parsed.path.startswith("/v1/donor/") and entry["marker"] != ["1"]:
            self.answer(handler, 403, {"error": "the request carries no X-Fleet-Donor: 1"})
            return
        with self.lock:
            failing = self.fail.get((method, parsed.path))
            failure = failing.pop(0) if failing else None
        failure, wait = failure if isinstance(failure, tuple) else (failure, None)
        if failure is None or self.land:
            status, answer = self.route(method, parsed.path, query, body, entry["content_type"] or "")
        if failure is not None:
            status, answer = failure, {"error": f"the server answered HTTP {failure} this time"}
        self.answer(handler, status, answer, wait=wait)

    @staticmethod
    def answer(handler, status: int, answer: dict, close: bool = False, wait: str | None = None) -> None:
        data = json.dumps(answer).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(data)))
        if close:
            handler.send_header("Connection", "close")
        if wait is not None:
            handler.send_header("Retry-After", wait)
        handler.end_headers()
        handler.wfile.write(data)

    def cut(self, handler, length: int) -> None:
        """A push read in part: refused as Go's http.MaxBytesReader and closeWriteAndWait do, or dropped."""
        handler.rfile.read(min(length, 64 * 1024))
        handler.close_connection = True
        if self.drop_push:
            return  # the close with the body unread resets the connection
        self.answer(handler, 413, {"error": f"the bundle is larger than {self.max_bundle >> 20} MiB"}, close=True)
        handler.wfile.flush()
        handler.connection.shutdown(socket.SHUT_WR)
        time.sleep(0.5)

    def route(self, method: str, path: str, query: dict, body: bytes, content_type: str):
        if (method, path) in self.refuse:
            status, message = self.refuse[(method, path)]
            return status, {"error": message}
        parts = path.strip("/").split("/")
        if method == "GET" and path == "/v1/donor/whoami":
            return 200, self.whoami
        if method == "GET" and path == "/v1/donor/envs":
            return 200, self.envs
        if method == "GET" and path == "/v1/donor/next":
            if "capabilities" not in query:
                return 400, {"error": "capabilities is required"}
            if self.next is None:
                return 404, {"error": "no fleet task is free and ready for donor-dev"}
            return 200, {**self.next, **({"feature": int(query["feature"])} if "feature" in query else {})}
        if parts[:3] == ["v1", "donor", "claims"] and len(parts) == 4 and parts[3].isdigit():
            n = int(parts[3])
            lease = self.lease or stamp(time.time() + 4 * 3600)
            fields = {"session": session_of(n), "base_branch": self.bases.get(n, "main")}
            if method == "POST":
                result = "renewed" if n in self.claims else "created"
                if n not in self.claims and self.keeps_windows:
                    self.windows.setdefault(n, []).append(self.claimed_at or stamp(time.time()))
                self.claims.add(n)
                answer = {**self.claim_answer(n, f"#{n}: claimed by claude/donor-dev, lease until {lease}"), **fields,
                          "result": result, "claimed_from": self.claimed_from}
                return 201, {key: value for key, value in answer.items() if key not in self.omit}
            if method == "DELETE" and n in self.no_ref:
                # The broker ends no window a release ended before, and names none.
                return 200, {"issue": n, "holder": "claude/donor-dev", "message": self.NO_REF.format(n=n),
                             "claimed_at": None}
            if n not in self.claims:
                return 403, {"error": f"#{n} is not your claim"}
            if method == "DELETE":
                self.claims.discard(n)
                return 200, self.claim_answer(n, self.RELEASED.format(n=n))
            return 200, {**self.claim_answer(n, f"#{n}: renewed, lease until {lease}"), **fields}
        if method == "POST" and parts[:3] == ["v1", "donor", "claims"] and parts[4:] == ["usage"]:
            return self.usage(int(parts[3]), body)
        if parts[:3] == ["v1", "donor", "claims"] and parts[4:5] == ["preflight"] and \
                (method, len(parts)) in (("POST", 5), ("GET", 6)):
            return self.preflight(int(parts[3]), parts[5] if method == "GET" else None, query, body)
        if method == "POST" and path == "/v1/donor/token":
            kind, issue = query.get("kind"), query.get("issue")
            if kind == "ado" and self.ado and issue is not None:
                if int(issue) not in self.claims:
                    return 403, {"error": f"no live claim of yours on #{issue}"}
                with self.lock:
                    self.minted += 1
                    token = f"ado-{issue}-{self.minted}"
                return 201, {"token": token, "expires_at": rfc3339(3600), "scope": "vso.code vso.packaging",
                             "name": f"lend-broker {REPOSITORY}#{issue} dev"}
            if kind != "github":
                return 400, {"error": "kind=github is the one token the broker mints"}
            if issue is not None and int(issue) not in self.claims:
                return 403, {"error": f"no live claim of yours on #{issue}"}
            with self.lock:
                self.minted += 1
                token = f"tok-{issue or 'read'}-{self.minted}"
            return 201, {"token": token, "expires_at": rfc3339(3600), "permissions": {"contents": "read"},
                         "repository": REPOSITORY}
        if method == "POST" and path == "/v1/donor/push":
            return self.push(query, body, content_type)
        if method == "GET" and parts[:3] == ["repos", *REPOSITORY.split("/")] and parts[3:4] == ["issues"]:
            n = int(parts[4])
            if n not in self.titles:
                return 404, {"message": "Not Found"}
            return 200, {"number": n, "title": self.titles[n], "html_url": f"https://example.com/issues/{n}"}
        return 404, {"error": f"no route {method} {path}"}

    def claim_answer(self, n: int, message: str) -> dict:
        claimed_at = self.windows[n][-1] if self.keeps_windows and self.windows.get(n) else None
        return {"issue": n, "holder": "claude/donor-dev", "message": message, "claimed_at": claimed_at}

    def usage(self, n: int, body: bytes):
        """The broker's checks of a report: the shape, the model ids, and a window of the caller's on n."""
        try:
            report = json.loads(body)
        except ValueError:
            return 400, {"error": "the body is no JSON"}
        if not isinstance(report, dict) or set(report) - USAGE_FIELDS:
            return 400, {"error": f"unknown fields {sorted(set(report) - USAGE_FIELDS)}"}
        if report.get("claimed_at") is None:
            return 400, {"error": "claimed_at is required"}
        models = report.get("models") or {}
        if any(not MODEL.fullmatch(name) or set(counts) - MODEL_FIELDS for name, counts in models.items()):
            return 400, {"error": "a model is a Claude model id"}
        if (report.get("first_message_at") is None) != (report.get("sessions", 0) == 0):
            return 400, {"error": "first_message_at and last_message_at come with a report of one session or more"}
        if report["claimed_at"] not in self.windows.get(n, []):
            return 403, {"error": f"{LOGIN} took no claim on #{n} at {report['claimed_at']} through the broker"}
        with self.lock:
            self.reports.append((n, report))
        return 200, {"issue": n, "claimed_at": report["claimed_at"], "reported": True}

    def push(self, query: dict, body: bytes, content_type: str):
        issue, lease = int(query["issue"]), query.get("lease")
        if issue not in self.claims:
            return 403, {"error": f"no live claim of yours on #{issue}"}
        lfs = None
        if content_type.startswith("multipart/form-data"):
            parts = multipart_parts(content_type, body)
            if not parts or parts[0][0] != "bundle" or parts[0][1] is not None:
                return 422, {"error": "the first part is the bundle"}
            body, lfs = parts[0][2], {}
            for name, oid, content in parts[1:]:
                if name != "lfs" or hashlib.sha256(content).hexdigest() != oid:
                    return 422, {"error": f"the part {name} {oid} is no LFS object of its oid"}
                lfs[oid] = content
        elif content_type != "application/octet-stream":
            return 415, {"error": f"no body of {content_type}"}
        heads, prerequisites = bundle_header(body)
        record = {"issue": issue, "lease": lease, "heads": heads, "prerequisites": prerequisites,
                  "content_type": content_type.split(";")[0], "lfs": lfs}
        self.pushes.append(record)
        refused = one_ref(heads, issue)
        if refused:
            return 422, {"error": refused}
        sha, ref = heads[0]
        with tempfile.NamedTemporaryFile(suffix=".bundle", delete=False) as stream:
            stream.write(body)
        try:
            bare = ["git", "-C", str(self.box.github)]
            run = lambda *args: subprocess.run([*bare, *args], env=self.box.env, capture_output=True, text=True)  # noqa: E731
            if run("bundle", "verify", stream.name).returncode:
                return 422, {"error": "the bundle does not verify against GitHub"}
            old = run("rev-parse", "--verify", "-q", ref).stdout.strip()
            if lease and old != lease:
                return 409, {"error": f"stale lease: {ref} is at {old or 'nothing'}"}
            run("fetch", "-q", stream.name, f"{ref}:refs/incoming/x")
            if old and not lease and run("merge-base", "--is-ancestor", old, sha).returncode:
                run("update-ref", "-d", "refs/incoming/x")
                return 409, {"error": "non-fast-forward: a force needs a lease"}
            run("update-ref", ref, sha)
            run("update-ref", "-d", "refs/incoming/x")
        finally:
            os.unlink(stream.name)
        answer = {"issue": issue, "branch": ref[len("refs/heads/"):], "sha": sha, "result": "pushed"}
        return 200, answer if lfs is None else {**answer, "lfs": len(lfs)}

    def preflight(self, n: int, sha: str | None, query: dict, body: bytes):
        """A start of the pre-flight of the claim's branch, sha None, or a read of the run of sha."""
        if n not in self.claims:
            return 403, {"error": f"#{n} is not your claim: the broker runs pre-flights only for a live claim"}
        if sha is not None:
            record = self.runs.get(sha)
            if record is None or record["issue"] != n:
                return 404, {"error": f"the broker holds no pre-flight of {sha} for #{n}"}
            if record["state"] == "running" and record["states"]:
                self.end(record, record["states"].pop(0) if len(record["states"]) > 1 else record["states"][0])
            return 200, self.shown(record)
        base = query.get("base") or self.bases.get(n, "main")
        heads, prerequisites = bundle_header(body)
        self.preflights.append({"heads": heads, "prerequisites": prerequisites})
        refused = one_ref(heads, n)
        if refused:
            return 422, {"error": refused}
        with tempfile.NamedTemporaryFile(suffix=".bundle", delete=False) as stream:
            stream.write(body)
        try:
            verified = subprocess.run(["git", "-C", str(self.box.github), "bundle", "verify", stream.name],
                                      env=self.box.env, capture_output=True, text=True)
        finally:
            os.unlink(stream.name)
        if verified.returncode:
            return 422, {"error": "the bundle needs commits that neither main nor the branch on GitHub has"}
        sha = heads[0][0]
        going = next((record for record in self.runs.values()
                      if record["issue"] == n and record["state"] == "running"), None)
        if going and (going["sha"], going["base"]) == (sha, base):
            return 202, self.shown(going)
        held = self.runs.get(sha)
        if held and (held["state"], held["base"]) == ("passed", base):
            return 200, self.shown(held)
        if going:
            return 409, {"error": f"#{n}'s claim runs one pre-flight at a time, and the one of {going['sha']} on "
                                  f"{going['base']} runs on {going['cube']}: wait for its end, which GET "
                                  f"/v1/donor/claims/{n}/preflight/{going['sha']} answers, and start this one again"}
        self.runs[sha] = {"issue": n, "sha": sha, "base": base, "state": "running", "line": "", "cube": CUBE,
                          "started_at": stamp(time.time()), "finished_at": None, "tail": "",
                          "states": list(self.run_states)}
        return 202, self.shown(self.runs[sha])

    def end(self, record: dict, state: str) -> None:
        """The run moves on to state."""
        if state == "running":
            return
        record.update(state=state, finished_at=stamp(time.time()))
        if state == "passed":
            record["line"] = pass_line(record["sha"], record["base"])
        else:
            record["tail"] = self.run_tail

    @staticmethod
    def shown(record: dict) -> dict:
        """The record as the broker answers it."""
        return {key: value for key, value in record.items() if key != "states"}


def one_ref(heads: list, n: int) -> str | None:
    """Why the broker refuses a bundle of these heads for claim n, None when it takes it: one ref,
    refs/heads/<n>-<slug> or refs/heads/tooling/<n>."""
    if len(heads) != 1:
        return (f"the bundle carries {len(heads)} refs: it must carry one, refs/heads/{n}-<slug> or "
                f"refs/heads/tooling/{n}")
    ref, prefix = heads[0][1], f"refs/heads/{n}-"
    slug = ref[len(prefix):] if ref.startswith(prefix) else ""
    if ref != f"refs/heads/tooling/{n}" and not (SLUG.fullmatch(slug) and len(slug) <= 100):
        return f"the bundle's ref is {ref}: it must be refs/heads/{n}-<slug> or refs/heads/tooling/{n}"
    return None


def bundle_header(body: bytes) -> tuple:
    """(heads, prerequisites) a git bundle's header names: [sha, ref] of each ref, and each prerequisite's sha."""
    header = body.split(b"\n\n", 1)[0].decode("utf-8", "replace").splitlines()
    prerequisites = [line[1:41] for line in header if line.startswith("-")]
    heads = [line.split(" ", 1) for line in header[1:] if line[:1] not in ("-", "@") and " " in line]
    return heads, prerequisites


def pass_line(sha: str, base: str) -> str:
    """A pass record's line, as the checkout's pre-flight writes it."""
    return (f"{sha} passed 2026-12-16T10:41:07+0100 on origin/{base} {'b' * 40}: docs 14 s, frontend-checks 298 s; "
            f"outside _docs/: {'c' * 40} {'d' * 40}")


def multipart_parts(content_type: str, body: bytes) -> list:
    """(name, filename, content) of each part of a multipart/form-data body, strict about the CRLFs."""
    found = re.search(r'boundary="?([^";]+)"?', content_type)
    if not found:
        return []
    delimiter = b"\r\n--" + found.group(1).encode()
    chunks = (b"\r\n" + body).split(delimiter)
    if chunks[0] or not chunks[-1].startswith(b"--"):
        return []
    parts = []
    for chunk in chunks[1:-1]:
        head, separator, content = chunk.partition(b"\r\n\r\n")
        disposition = next((line for line in head.decode().split("\r\n")
                            if line.lower().startswith("content-disposition: form-data;")), "")
        name = re.search(r'; name="([^"]*)"', disposition)
        filename = re.search(r'; filename="([^"]*)"', disposition)
        if not (separator and head.startswith(b"\r\n") and name):
            return []
        parts.append((name.group(1), filename.group(1) if filename else None, content))
    return parts


class Listener:
    """A TCP port on 127.0.0.1 that takes connections, as an env VM's ssh or Oracle port; closed, it refuses them."""

    def __init__(self):
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen(16)
        self.port = self.socket.getsockname()[1]

    def close(self) -> None:
        self.socket.close()


def refused_port() -> int:
    """A port on 127.0.0.1 nothing listens on."""
    listener = Listener()
    listener.close()
    return listener.port


class FleetCase(unittest.TestCase):
    """A sandbox, a fake broker named by PEP_FLEET_BROKER, and this process's environment set to the sandbox's."""

    def setUp(self):
        self.box = Sandbox()
        self.addCleanup(self.box.close)
        self.broker = FakeBroker(self.box)
        self.addCleanup(self.broker.close)
        self.box.env["PEP_FLEET_BROKER"] = self.broker.url
        self.box.env["PEP_FLEET_GITHUB_API"] = self.broker.url
        for patcher in (mock.patch.dict(os.environ, self.box.env, clear=True),
                        mock.patch.object(pepfleet, "_broker", None),
                        mock.patch.object(pepfleet, "RETRY_WAITS", (0, 0, 0)),
                        mock.patch.object(pepfleet, "TAILSCALE_APP_CLI", str(self.box.root / "no-app")),
                        mock.patch.object(tools, "BREW_PATHS", (str(self.box.homebrew / "brew"),)),
                        mock.patch.object(tools, "WAIT_POLL", 0.02)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.store = server.TokenStore()
        self.fleet = tools.Fleet(self.store, platform="darwin")

    def lines(self, text: str) -> list:
        return [line for line in text.splitlines() if line.strip()]

    @staticmethod
    def plugins_root() -> Path:
        """Where Claude Code keeps its plugin cache and installed_plugins.json: CLAUDE_CODE_PLUGIN_CACHE_DIR where it is
        set, else plugins in CLAUDE_CONFIG_DIR."""
        root = os.environ.get("CLAUDE_CODE_PLUGIN_CACHE_DIR")
        return Path(os.path.expanduser(root)) if root else Path(os.environ["CLAUDE_CONFIG_DIR"]) / "plugins"

    def cached_plugin(self, version: str, marketplace: str = "polypoint-skills") -> Path:
        """pep-fleet's folder of version in Claude Code's plugin cache, where an install of it goes."""
        return self.plugins_root() / "cache" / marketplace / "pep-fleet" / version

    def runs_plugin(self, version: str) -> None:
        """The MCP server as Claude Code starts it: from the cached folder of version, with that version's manifest."""
        root = self.cached_plugin(version)
        (root / ".claude-plugin").mkdir(parents=True)
        (root / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "pep-fleet", "version": version}))
        patcher = mock.patch.object(pepfleet, "PLUGIN_ROOT", root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def install(self, version: str, path: Path | None = None) -> dict:
        """An install as Claude Code lists it, in the cached folder of version unless path names another."""
        return {"scope": "user", "installPath": str(path or self.cached_plugin(version)), "version": version,
                "installedAt": "2026-12-01T09:00:00.000Z", "lastUpdated": "2026-12-01T09:00:00.000Z",
                "gitCommitSha": "0" * 40}

    def installed_plugins(self, listing) -> None:
        """Claude Code's installed_plugins.json in its plugins root: listing as JSON, or a str as the file's text."""
        path = self.plugins_root() / "installed_plugins.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(listing if isinstance(listing, str) else json.dumps(listing))

    def installed(self, *installs: dict) -> None:
        """An installed_plugins.json in the form Claude Code writes, with these installs under pep-fleet's key."""
        self.installed_plugins({"version": 2, "plugins": {"pep-fleet@polypoint-skills": list(installs)}})


class ServerProcess:
    """lib/server.py as Claude Code starts it, with a reader for its stdout."""

    def __init__(self, env: dict):
        self.stderr = tempfile.TemporaryFile()
        self.process = subprocess.Popen([sys.executable, str(LIB / "server.py")], stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=self.stderr, env=env)
        self.socket = Path(env["XDG_STATE_HOME"]) / "pep-fleet" / "run" / f"{self.process.pid}.sock"
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        deadline = time.time() + 15
        while not self.socket.exists():
            if time.time() > deadline or self.process.poll() is not None:
                raise AssertionError(f"the server made no socket: {self.log()}")
            time.sleep(0.02)

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(json.loads(line))

    def send(self, message: dict) -> None:
        self.process.stdin.write((json.dumps(message) + "\n").encode())
        self.process.stdin.flush()

    def receive(self, timeout: float = 30) -> dict:
        return self.lines.get(timeout=timeout)

    def ask(self, id_, method: str, params: dict | None = None) -> dict:
        self.send({"jsonrpc": "2.0", "id": id_, "method": method, **({"params": params} if params else {})})
        return self.receive()

    def log(self) -> str:
        self.stderr.seek(0)
        return self.stderr.read().decode("utf-8", "replace")

    def stop(self) -> int:
        if self.process.returncode is not None:
            return self.process.returncode
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            code = self.process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.process.kill()
            code = self.process.wait()
        self.reader.join(5)
        self.process.stdout.close()
        self.stderr.close()
        return code
