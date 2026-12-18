"""The MCP server as Claude Code runs it: the handshake, the tool list and calls, and the token socket."""

import json
import os
import queue
import stat
import subprocess
import sys
import threading
import unittest
from unittest import mock

from tests.support import BIN, FleetCase, ServerProcess, pepfleet, server

VERSION = json.loads((pepfleet.PLUGIN_ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]


class ServerTest(FleetCase):
    def setUp(self):
        super().setUp()
        self.server = ServerProcess(dict(os.environ))
        self.addCleanup(self.server.stop)

    def test_initialize_echoes_a_supported_version_and_offers_the_newest_otherwise(self):
        answer = self.server.ask(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                   "clientInfo": {"name": "test", "version": "1"}})
        self.assertEqual(answer["id"], 1)
        result = answer["result"]
        self.assertEqual(result["protocolVersion"], "2025-06-18")
        self.assertEqual(result["serverInfo"], {"name": "pep-fleet", "version": VERSION})
        self.assertIn("tools", result["capabilities"])
        answer = self.server.ask(2, "initialize", {"protocolVersion": "2099-01-01"})
        self.assertEqual(answer["result"]["protocolVersion"], "2025-11-25")

    def test_a_notification_gets_no_answer_and_ping_answers_empty(self):
        self.server.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        answer = self.server.ask(3, "ping")
        self.assertEqual(answer, {"jsonrpc": "2.0", "id": 3, "result": {}})

    def test_tools_list_names_the_seven_tools_with_their_schemas(self):
        tools = self.server.ask(4, "tools/list")["result"]["tools"]
        self.assertEqual([tool["name"] for tool in tools],
                         ["fleet_setup", "fleet_health", "fleet_take_task", "fleet_status", "fleet_wait",
                          "fleet_preflight", "fleet_release"])
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertTrue(tool["description"])
        release = next(tool for tool in tools if tool["name"] == "fleet_release")
        self.assertEqual(release["inputSchema"]["required"], ["issue"])
        self.assertEqual(release["inputSchema"]["properties"]["remove_worktree"]["type"], "boolean")
        wait = next(tool for tool in tools if tool["name"] == "fleet_wait")
        self.assertEqual(wait["inputSchema"]["required"], ["issues"])
        self.assertEqual(wait["inputSchema"]["properties"]["issues"]["items"], {"type": "integer", "minimum": 1})
        preflight = next(tool for tool in tools if tool["name"] == "fleet_preflight")
        self.assertEqual(sorted(preflight["inputSchema"]["properties"]), ["sha", "timeout"])
        self.assertNotIn("required", preflight["inputSchema"])
        self.assertFalse(preflight["inputSchema"]["additionalProperties"])
        self.assertIn("not the working tree", preflight["description"])
        setup = next(tool for tool in tools if tool["name"] == "fleet_setup")
        self.assertEqual(setup["inputSchema"]["properties"]["references"]["additionalProperties"], {"type": "string"})
        self.assertIn("references", setup["description"])

    def test_an_unknown_method_is_32601_and_an_unknown_tool_32602(self):
        self.assertEqual(self.server.ask(5, "resources/list")["error"]["code"], -32601)
        self.assertEqual(self.server.ask(6, "tools/call", {"name": "fleet_nothing"})["error"]["code"], -32602)

    def test_a_tool_call_answers_its_text_and_a_failure_is_an_error_result(self):
        answer = self.server.ask(7, "tools/call", {"name": "fleet_status", "arguments": {}})
        result = answer["result"]
        self.assertFalse(result["isError"])
        self.assertIn(f"broker: {self.broker.url}", result["content"][0]["text"])
        answer = self.server.ask(8, "tools/call", {"name": "fleet_release", "arguments": {"issue": "x"}})
        self.assertTrue(answer["result"]["isError"])
        self.assertEqual(answer["result"]["content"][0]["text"], "issue is an issue number")

    def test_the_token_socket_is_the_owners_only(self):
        mode = stat.S_IMODE(self.server.socket.stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(stat.S_IMODE(self.server.socket.parent.parent.stat().st_mode), 0o700)

    def test_pep_fleet_token_prints_the_brokers_token_and_the_server_holds_it(self):
        first = subprocess.run([str(BIN / "pep-fleet-token"), "github"], capture_output=True, text=True)
        second = subprocess.run([str(BIN / "pep-fleet-token"), "github"], capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout.strip(), "tok-read-1")
        self.assertEqual(second.stdout.strip(), "tok-read-1")
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/token")), 1)

    def test_pep_fleet_token_with_an_issue_asks_for_the_claims_token(self):
        self.broker.claims.add(7)
        result = subprocess.run([str(BIN / "pep-fleet-token"), "github", "--issue", "7"], capture_output=True,
                                text=True)
        self.assertEqual(result.stdout.strip(), "tok-7-1")
        self.assertEqual(self.broker.seen("POST", "/v1/donor/token")[0]["query"], {"kind": "github", "issue": "7"})

    def test_an_ado_token_the_broker_does_not_mint_is_one_line_and_held_briefly(self):
        for _ in range(2):
            result = subprocess.run([str(BIN / "pep-fleet-token"), "ado"], capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, "")
            self.assertIn("the broker serves no ado token yet: kind=github is the one token the broker mints",
                          result.stderr)
        self.assertEqual(len(self.broker.seen("POST", "/v1/donor/token")), 1)

    def test_the_credential_helper_answers_github_com_with_the_read_token_only(self):
        helper = str(BIN / "git-credential-pepfleet")
        result = subprocess.run([helper, "get"], input="protocol=https\nhost=github.com\npath=acme/vinculum.git\n\n",
                                capture_output=True, text=True)
        answer = dict(line.split("=", 1) for line in result.stdout.splitlines())
        self.assertEqual(answer["username"], "x-access-token")
        self.assertEqual(answer["password"], "tok-read-1")
        self.assertTrue(answer["password_expiry_utc"].isdigit())
        self.assertEqual(self.broker.seen("POST", "/v1/donor/token")[0]["query"], {"kind": "github"})
        other = subprocess.run([helper, "get"], input="protocol=https\nhost=example.com\n\n", capture_output=True,
                               text=True)
        self.assertEqual(other.stdout, "")
        for action in ("store", "erase"):
            done = subprocess.run([helper, action], input="protocol=https\nhost=github.com\npassword=x\n\n",
                                  capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_the_server_removes_its_socket_when_its_input_ends(self):
        self.assertEqual(self.server.stop(), 0)
        self.assertFalse(self.server.socket.exists())


class Answers:
    """The server's stdout, each message it writes put on a queue."""

    def __init__(self):
        self.messages = queue.Queue()

    def write(self, data: bytes) -> None:
        self.messages.put(json.loads(data))

    def flush(self) -> None:
        pass


class WaitBesideOtherToolsTest(FleetCase):
    def call(self, id_, name, arguments):
        self.server.dispatch({"jsonrpc": "2.0", "id": id_, "method": "tools/call",
                              "params": {"name": name, "arguments": arguments}})

    def test_a_status_call_is_answered_while_a_wait_runs(self):
        pepfleet.write_claim({"issue": 7, "branch": "7-task", "worktree": str(self.box.root / "work-7-task")})
        read, polled = pepfleet.read_claim, threading.Event()

        def read_claim(n):  # the wait's first read, which finds the claim held
            record = read(n)
            polled.set()
            return record

        patcher = mock.patch.object(pepfleet, "read_claim", read_claim)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.server = server.Server(self.fleet)
        self.server.out = Answers()
        self.call(1, "fleet_wait", {"issues": [7], "timeout": 60})
        self.assertTrue(polled.wait(30))
        self.call(2, "fleet_status", {})
        status = self.server.out.messages.get(timeout=30)
        self.assertEqual(status["id"], 2)
        self.assertIn("#7 7-task: worktree", status["result"]["content"][0]["text"])
        pepfleet.forget_claim(7)
        wait = self.server.out.messages.get(timeout=30)
        self.assertEqual(wait["id"], 1)
        self.assertEqual(wait["result"], {"content": [{"type": "text", "text": "#7 stopped: its record is gone"}],
                                          "isError": False})


class NoServerTest(FleetCase):
    def test_a_client_without_a_server_says_to_start_a_session(self):
        result = subprocess.run([str(BIN / "pep-fleet-token"), "github"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr.strip(), f"pep-fleet-token: {pepfleet.NO_SERVER}")

    def test_a_server_removes_the_sockets_of_dead_servers_and_clients_skip_them(self):
        run = pepfleet.state_dir() / "run"
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        stale = run / f"{dead.pid}.sock"
        stale.write_text("")
        result = subprocess.run([str(BIN / "pep-fleet-token"), "github"], capture_output=True, text=True)
        self.assertIn(pepfleet.NO_SERVER, result.stderr)
        process = ServerProcess(dict(os.environ))
        try:
            self.assertFalse(stale.exists())
            self.assertEqual([path.name for path in run.iterdir()], [process.socket.name])
        finally:
            process.stop()


if __name__ == "__main__":
    unittest.main()
