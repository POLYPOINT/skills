"""What the pep-fleet tests share: a sandbox of temporary directories, fake tools, a fake GitHub repository and a
fake broker on 127.0.0.1.

The sandbox's PATH holds temporary directories only: one of fakes, one with links to the real git, ssh-keygen and
python3. Its git runs without auto-maintenance and without the system's or the user's config.
"""

from __future__ import annotations

import http.server
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib"
BIN = ROOT / "bin"
HOOK = ROOT / "hooks" / "claim-renew.py"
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
elif name in ("claude", "codex"):
    with open(os.path.join(ROOT, "versions", name)) as version:
        print(version.read().strip())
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
            path.write_text(FAKE.format(python=sys.executable, root=str(self.root)))
            path.chmod(0o755)

    def calls(self) -> list:
        try:
            with open(self.root / "calls.log") as log:
                return [json.loads(line) for line in log]
        except FileNotFoundError:
            return []

    def tailscale(self, login: str = LOGIN, backend: str = "Running", peers: dict | None = None) -> None:
        status = {"BackendState": backend, "Self": {"UserID": 7, "Online": True},
                  "User": {"7": {"ID": 7, "LoginName": login}}, "Peer": peers or {}}
        (self.root / "tailscale.json").write_text(json.dumps(status))

    def docker_up(self) -> None:
        (self.root / "docker-up").touch()

    def git(self, *args: str, cwd: Path | None = None) -> str:
        result = subprocess.run(["git", *args], cwd=cwd, env=self.env, capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
        return result.stdout.rstrip("\n")

    def make_github(self) -> None:
        """GitHub's repository, bare, with a main of one commit that holds the version pin."""
        seed = self.root / "seed"
        seed.mkdir()
        self.git("init", "-q", cwd=seed)
        (seed / "_fleet").mkdir()
        (seed / "_fleet" / "versions.json").write_text(json.dumps(
            {"claude": {"version": CLAUDE}, "codex": {"version": CODEX}, "t3": {"version": "0.1.9"}}))
        (seed / "README.md").write_text("vinculum\n")
        self.git("add", "-A", cwd=seed)
        self.git("commit", "-q", "-m", "seed", cwd=seed)
        self.github.parent.mkdir(parents=True)
        self.git("clone", "-q", "--bare", str(seed), str(self.github))

    def github_branch(self, branch: str, files: dict) -> str:
        """A branch on GitHub, one commit on top of main; its sha."""
        seed = self.root / "seed"
        self.git("checkout", "-q", "-b", branch, "main", cwd=seed)
        for name, text in files.items():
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


class FakeBroker:
    """The broker's donor routes and GitHub's issue route, on 127.0.0.1. Pushes land in the sandbox's GitHub."""

    def __init__(self, box: Sandbox):
        self.box = box
        self.requests = []
        self.whoami = {"login": LOGIN, "handle": "dev", "host": "donor-dev", "kind": "lender",
                       "named_kind": "team developer"}
        self.next = {"issue": 42, "title": "Make the thing work", "url": "https://example.com/issues/42",
                     "kind": "lender"}
        self.titles = {7: "PEP: Ä tidy-up of the Dienste popup, which stays closed when the Planblatt reloads"}
        self.claims = set()
        # The broker's claim windows: per issue the claimed_at of each, the live claim's last. claimed_at names the
        # next window's start, now when None; keeps_windows False answers claimed_at null, as before the broker kept
        # them.
        self.windows = {}
        self.claimed_at = None
        self.keeps_windows = True
        self.lease = None  # the lease's end claim.py's line names; four hours from now when None
        self.reports = []  # (issue, body) of each usage report taken
        self.hold = {}  # (method, path) -> an Event the answer waits for
        self.refuse = {}
        self.pushes = []
        self.minted = 0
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
        body = handler.rfile.read(length) if length else b""
        entry = {"method": method, "path": parsed.path, "query": query, "length": len(body),
                 "authorization": handler.headers.get("Authorization"),
                 "content_type": handler.headers.get("Content-Type"), "body": body}
        with self.lock:
            self.requests.append(entry)
        if (method, parsed.path) in self.hold:
            self.hold[(method, parsed.path)].wait(30)
        status, answer = self.route(method, parsed.path, query, body)
        data = json.dumps(answer).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def route(self, method: str, path: str, query: dict, body: bytes):
        if (method, path) in self.refuse:
            status, message = self.refuse[(method, path)]
            return status, {"error": message}
        parts = path.strip("/").split("/")
        if method == "GET" and path == "/v1/donor/whoami":
            return 200, self.whoami
        if method == "GET" and path == "/v1/donor/next":
            if "capabilities" not in query:
                return 400, {"error": "capabilities is required"}
            if self.next is None:
                return 404, {"error": "no fleet task is free and ready for donor-dev"}
            return 200, {**self.next, **({"feature": int(query["feature"])} if "feature" in query else {})}
        if parts[:3] == ["v1", "donor", "claims"] and len(parts) == 4 and parts[3].isdigit():
            n = int(parts[3])
            lease = self.lease or stamp(time.time() + 4 * 3600)
            if method == "POST":
                if n not in self.claims and self.keeps_windows:
                    self.windows.setdefault(n, []).append(self.claimed_at or stamp(time.time()))
                self.claims.add(n)
                return 201, self.answer(n, f"#{n}: claimed by claude/donor-dev, lease until {lease}")
            if n not in self.claims:
                return 403, {"error": f"#{n} is not your claim"}
            if method == "DELETE":
                self.claims.discard(n)
                return 200, self.answer(n, f"#{n}: released the claim")
            return 200, self.answer(n, f"#{n}: renewed, lease until {lease}")
        if method == "POST" and parts[:3] == ["v1", "donor", "claims"] and parts[4:] == ["usage"]:
            return self.usage(int(parts[3]), body)
        if method == "POST" and path == "/v1/donor/token":
            kind, issue = query.get("kind"), query.get("issue")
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
            return self.push(query, body)
        if method == "GET" and parts[:3] == ["repos", *REPOSITORY.split("/")] and parts[3:4] == ["issues"]:
            n = int(parts[4])
            if n not in self.titles:
                return 404, {"message": "Not Found"}
            return 200, {"number": n, "title": self.titles[n], "html_url": f"https://example.com/issues/{n}"}
        return 404, {"error": f"no route {method} {path}"}

    def answer(self, n: int, message: str) -> dict:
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

    def push(self, query: dict, body: bytes):
        issue, lease = int(query["issue"]), query.get("lease")
        if issue not in self.claims:
            return 403, {"error": f"no live claim of yours on #{issue}"}
        header = body.split(b"\n\n", 1)[0].decode("utf-8", "replace").splitlines()
        prerequisites = [line[1:41] for line in header if line.startswith("-")]
        heads = [line.split(" ", 1) for line in header[1:] if line[:1] not in ("-", "@") and " " in line]
        record = {"issue": issue, "lease": lease, "heads": heads, "prerequisites": prerequisites}
        self.pushes.append(record)
        if len(heads) != 1 or not heads[0][1].startswith(f"refs/heads/{issue}-"):
            return 422, {"error": "the bundle holds one ref, the claim's branch"}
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
        return 200, {"issue": issue, "branch": ref[len("refs/heads/"):], "sha": sha, "result": "pushed"}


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
                        mock.patch.object(pepfleet, "TAILSCALE_APP_CLI", str(self.box.root / "no-app")),
                        mock.patch.object(tools, "BREW_PATHS", (str(self.box.homebrew / "brew"),))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.store = server.TokenStore()
        self.fleet = tools.Fleet(self.store, platform="darwin")

    def lines(self, text: str) -> list:
        return [line for line in text.splitlines() if line.strip()]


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
