#!/usr/bin/env python3
"""The pep-fleet MCP server: JSON-RPC 2.0 over stdio, one message per line, logs on stderr.

Beside the protocol it listens on run/<pid>.sock in the state directory, mode 0600, for the git credential helper,
git-remote-pepfleet and pep-fleet-token. Each request there is one JSON line, {"kind": "github"|"ado"} with an
optional "issue"; the answer is one line, {"token", "expires_at", "repository"} or {"error"}. Tokens come from the
broker on demand and stay in this process's memory only.

At its start it sends the usage reports of the claims that ended without one (lib/usage.py), in a thread of its
own, so the handshake never waits on the broker.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import socketserver
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import pepfleet  # noqa: E402
import tools  # noqa: E402
import usage  # noqa: E402
from pepfleet import BrokerError, FleetError  # noqa: E402

# Newest first: an initialize naming one of these gets it back, any other the newest.
PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = ("Tools for taking PEP fleet tasks on this machine through the fleet's broker: fleet_setup once, "
                "fleet_health to check, fleet_take_task to claim a task and make its worktree, fleet_status, "
                "fleet_wait to wait until a held claim stops, fleet_preflight in a claim's worktree to have the "
                "broker run the pre-flight of the claim's branch, and fleet_release.")
# Tools that wait and run beside the others: under the tool lock, a fleet_wait or a fleet_preflight would hold up
# every other call of the session for its whole wait. Neither writes this machine's state.
UNLOCKED = frozenset({"fleet_wait", "fleet_preflight"})


def log(text: str) -> None:
    print(f"pep-fleet: {text}", file=sys.stderr, flush=True)


def plugin_version() -> str:
    manifest = pepfleet.read_json(pepfleet.PLUGIN_ROOT / ".claude-plugin" / "plugin.json") or {}
    return manifest.get("version", "0")


class TokenStore:
    """The broker's tokens by kind and issue, held until shortly before they expire. A refusal is held briefly, so
    a kind the broker does not serve does not reach it on every call."""

    MARGIN = 300
    REFUSAL = 60

    def __init__(self):
        self._lock = threading.Lock()
        self._locks = {}
        self._held = {}

    def get(self, kind: str, issue: int | None = None) -> dict:
        key = (kind, issue)
        with self._lock:
            lock = self._locks.setdefault(key, threading.Lock())
        with lock:
            held = self._held.get(key)
            # A claim's token is held while its record is: a release in any session deletes the record.
            if held and issue is not None and not pepfleet.claim_file(issue).exists():
                held = None
            if held and held[0] > time.time():
                if "error" in held[1]:
                    raise FleetError(held[1]["error"])
                return held[1]
            try:
                answer = pepfleet.request("POST", "/v1/donor/token", {"kind": kind, "issue": issue})
            except BrokerError as error:
                message = error.message
                if error.status == 400 and kind != "github":
                    message = f"the broker serves no {kind} token yet: {error.message}"
                if 400 <= error.status < 500:
                    self._held[key] = (time.time() + self.REFUSAL, {"error": message})
                raise FleetError(message) from None
            token, expires_at, repository = answer.get("token"), answer.get("expires_at"), answer.get("repository")
            try:
                expires = pepfleet.parse_time(expires_at)
            except ValueError:
                raise FleetError(f"the broker's {kind} token has no readable expiry: {expires_at!r}") from None
            if not isinstance(token, str) or not token:
                raise FleetError(f"the broker answered no {kind} token")
            value = {"token": token, "expires_at": expires_at, "repository": repository}
            self._held[key] = (expires - self.MARGIN, value)
            return value

    def forget(self, issue: int) -> None:
        """Drop the tokens of a released claim."""
        with self._lock:
            for key in [key for key in self._held if key[1] == issue]:
                del self._held[key]


class _TokenHandler(socketserver.StreamRequestHandler):
    timeout = pepfleet.TOKEN_SECONDS

    def handle(self):
        try:
            message = json.loads(self.rfile.readline(4096).decode("utf-8") or "null")
            kind = message.get("kind") if isinstance(message, dict) else None
            issue = message.get("issue") if isinstance(message, dict) else None
            if kind not in ("github", "ado"):
                answer = {"error": "kind is github or ado"}
            elif issue is not None and (not isinstance(issue, int) or isinstance(issue, bool) or issue < 1):
                answer = {"error": "issue is an issue number"}
            else:
                answer = self.server.store.get(kind, issue)
        except FleetError as error:
            answer = {"error": str(error)}
        except Exception as error:  # the socket answers whatever happens
            log("token request failed: " + "".join(traceback.format_exception_only(type(error), error)).strip())
            answer = {"error": f"the pep-fleet MCP server failed: {error}"}
        self.wfile.write((json.dumps(answer) + "\n").encode())


class _UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class TokenSocket:
    """This process's token socket, run/<pid>.sock."""

    def __init__(self, store: TokenStore):
        self.store = store
        self.path = pepfleet.state_dir() / "run" / f"{os.getpid()}.sock"
        self.server = None

    def start(self) -> None:
        run = self.path.parent
        for stale in run.glob("*.sock"):
            if stale == self.path or not stale.stem.isdigit() or not pepfleet.alive(int(stale.stem)):
                try:
                    stale.unlink()
                except FileNotFoundError:
                    pass
        umask = os.umask(0o177)
        try:
            self.server = _UnixServer(str(self.path), _TokenHandler)
        finally:
            os.umask(umask)
        os.chmod(self.path, 0o600)
        self.server.store = self.store
        threading.Thread(target=self.server.serve_forever, name="token-socket", daemon=True).start()

    def close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def error(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


class Server:
    """The MCP side: initialize, ping, tools/list and tools/call. A tool runs in a thread of its own, one at a time
    but for the UNLOCKED ones, so a ping is answered while a clone runs."""

    def __init__(self, fleet: tools.Fleet):
        self.fleet = fleet
        self.out = sys.stdout.buffer
        self._write = threading.Lock()
        self._tool = threading.Lock()

    def send(self, message: dict) -> None:
        data = json.dumps(message, separators=(",", ":")).encode() + b"\n"
        with self._write:
            self.out.write(data)
            self.out.flush()

    def serve(self) -> None:
        for line in sys.stdin.buffer:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                self.send(error(None, -32700, "parse error"))
                continue
            self.dispatch(message)

    def dispatch(self, message) -> None:
        if not isinstance(message, dict):
            self.send(error(None, -32600, "invalid request"))
            return
        method, id_ = message.get("method"), message.get("id")
        if not isinstance(method, str):
            if "result" not in message and "error" not in message:  # a response needs no answer
                self.send(error(id_, -32600, "invalid request"))
            return
        if "id" not in message:  # notifications/initialized, notifications/cancelled and the like
            return
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            version = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
            self.send({"jsonrpc": "2.0", "id": id_, "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "pep-fleet", "version": plugin_version()},
                "instructions": INSTRUCTIONS}})
        elif method == "ping":
            self.send({"jsonrpc": "2.0", "id": id_, "result": {}})
        elif method == "tools/list":
            self.send({"jsonrpc": "2.0", "id": id_, "result": {"tools": tools.TOOLS}})
        elif method == "tools/call":
            if params.get("name") not in tools.NAMES:
                self.send(error(id_, -32602, f"unknown tool: {params.get('name')}"))
                return
            threading.Thread(target=self.call, args=(id_, params), daemon=True).start()
        else:
            self.send(error(id_, -32601, f"method not found: {method}"))

    def call(self, id_, params: dict) -> None:
        name = params["name"]
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        with contextlib.nullcontext() if name in UNLOCKED else self._tool:
            try:
                text, failed = self.fleet.call(name, arguments)
            except Exception as failure:  # a tool's failure is its result, never the server's end
                log(f"{name} failed:\n{traceback.format_exc().rstrip()}")
                text, failed = f"{name} failed: {failure}", True
        self.send({"jsonrpc": "2.0", "id": id_,
                   "result": {"content": [{"type": "text", "text": text}], "isError": failed}})


def report_ended() -> None:
    try:
        for line in usage.report_ended():
            log(f"usage report on {line}")
    except Exception:  # the server serves its tools whatever the reports do
        log(f"usage reports failed:\n{traceback.format_exc().rstrip()}")


def _stop(signum, frame):
    raise SystemExit(128 + signum)


def main() -> int:
    store = TokenStore()
    sock = TokenSocket(store)
    try:
        sock.start()
    except OSError as failure:
        log(f"no token socket at {sock.path}: {failure}; git and pep-fleet-token cannot reach this server")
        sock = None
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _stop)
    threading.Thread(target=report_ended, name="usage-reports", daemon=True).start()
    try:
        Server(tools.Fleet(store)).serve()
    except KeyboardInterrupt:
        pass
    finally:
        if sock is not None:
            sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
