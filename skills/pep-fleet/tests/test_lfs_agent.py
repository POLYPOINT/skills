"""bin/git-lfs-pepfleet: the worktree's LFS transfer agent for pushes answers every upload complete and sends nothing."""

import json
import subprocess
import sys
import unittest

from tests.support import BIN

OID = "a" * 64


class LfsAgentTest(unittest.TestCase):
    def talk(self, *events):
        data = "".join(json.dumps(event) + "\n" for event in events)
        result = subprocess.run([sys.executable, str(BIN / "git-lfs-pepfleet")], input=data, capture_output=True,
                                text=True, timeout=30)
        return result.returncode, [json.loads(line) for line in result.stdout.splitlines()]

    def test_an_upload_is_complete_without_reading_the_object(self):
        code, answers = self.talk(
            {"event": "init", "operation": "upload", "remote": "origin", "concurrent": False,
             "concurrenttransfers": 1},
            {"event": "upload", "oid": OID, "size": 12, "path": "/nonexistent/object", "action": None},
            {"event": "terminate"})
        self.assertEqual((code, answers), (0, [{}, {"event": "complete", "oid": OID}]))

    def test_an_upload_to_another_remote_fails_at_init(self):
        code, answers = self.talk({"event": "init", "operation": "upload", "remote": "mine", "concurrent": False,
                                   "concurrenttransfers": 1}, {"event": "terminate"})
        self.assertEqual(code, 0)
        self.assertIn("mine would get the commits without them", answers[0]["error"]["message"])
        self.assertEqual(self.talk({"event": "init", "operation": "upload", "remote": "pepfleet::7"},
                                   {"event": "terminate"}), (0, [{}]))

    def test_a_download_is_an_error_for_its_oid(self):
        code, answers = self.talk({"event": "init", "operation": "download", "remote": "origin"},
                                  {"event": "download", "oid": OID, "size": 12, "action": None},
                                  {"event": "terminate"})
        self.assertEqual(code, 0)
        self.assertEqual(answers[1]["event"], "complete")
        self.assertEqual(answers[1]["oid"], OID)
        self.assertIn("downloads go to lfs.url", answers[1]["error"]["message"])


if __name__ == "__main__":
    unittest.main()
