"""Finding the broker on the tailnet, and the helpers that read Tailscale's status and the broker's times."""

import os
import unittest
from unittest import mock

from tests.support import LOGIN, FleetCase, pepfleet


def peer(ip, online=True, tags=("tag:fleet",)):
    return {"HostName": "h", "Online": online, "Tags": list(tags) if tags else None,
            "TailscaleIPs": [ip, "fd7a:115c:a1e0::1"] if ip else ["fd7a:115c:a1e0::2"]}


class DiscoveryTest(FleetCase):
    def setUp(self):
        super().setUp()
        del os.environ["PEP_FLEET_BROKER"]
        self.box.fake("tailscale")
        patcher = mock.patch.object(pepfleet, "BROKER_PORT", self.broker.port)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_online_tagged_peer_that_answers_whoami_is_the_broker_and_is_kept(self):
        self.box.tailscale(peers={"a": peer("127.0.0.1", online=False), "b": peer("127.0.0.1", tags=None),
                                  "c": peer(None), "d": peer("127.0.0.1")})
        self.assertEqual(pepfleet.broker_url(), self.broker.url)
        self.assertEqual((pepfleet.state_dir() / "broker").read_text().strip(), self.broker.url)
        os.unlink(self.box.fakes / "tailscale")
        pepfleet._broker = None
        self.assertEqual(pepfleet.request("GET", "/v1/donor/whoami")["login"], LOGIN)

    def test_a_kept_url_that_no_longer_connects_is_searched_for_again(self):
        self.box.tailscale(peers={"d": peer("127.0.0.1")})
        (pepfleet.state_dir() / "broker").write_text("http://127.0.0.1:9\n")
        self.assertEqual(pepfleet.request("GET", "/v1/donor/whoami")["login"], LOGIN)
        self.assertEqual((pepfleet.state_dir() / "broker").read_text().strip(), self.broker.url)

    def test_no_tagged_peer_online_says_so(self):
        self.box.tailscale(peers={"a": peer("127.0.0.1", tags=None)})
        with self.assertRaisesRegex(pepfleet.FleetError, "no tagged peer is online"):
            pepfleet.broker_url()

    def test_a_broker_that_refuses_the_login_is_named(self):
        self.box.tailscale(peers={"d": peer("127.0.0.1")})
        self.broker.refuse[("GET", "/v1/donor/whoami")] = (403, "a tagged device is no donor")
        with self.assertRaisesRegex(pepfleet.FleetError, "the broker refuses this machine: .* a tagged device"):
            pepfleet.broker_url()

    def test_the_override_wins(self):
        os.environ["PEP_FLEET_BROKER"] = "http://127.0.0.1:1/"
        self.assertEqual(pepfleet.broker_url(), "http://127.0.0.1:1")
        self.assertEqual(self.box.calls(), [])


class HelpersTest(unittest.TestCase):
    def test_the_tailnet_login_is_the_self_users(self):
        status = {"Self": {"UserID": 12}, "User": {"12": {"LoginName": LOGIN}, "13": {"LoginName": "x"}}}
        self.assertEqual(pepfleet.tailnet_login(status), LOGIN)
        self.assertIsNone(pepfleet.tailnet_login({"Self": {}}))

    def test_times_as_go_and_github_write_them(self):
        self.assertEqual(pepfleet.parse_time("2026-01-02T03:04:05Z"), 1767323045.0)
        self.assertAlmostEqual(pepfleet.parse_time("2026-01-02T03:04:05.123456789Z"), 1767323045.123456)
        self.assertEqual(pepfleet.parse_time("2026-01-02T04:04:05+01:00"), 1767323045.0)
        with self.assertRaises(ValueError):
            pepfleet.parse_time("yesterday")


if __name__ == "__main__":
    unittest.main()
