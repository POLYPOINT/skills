"""pepfleet.request against the fake broker: which answers it asks again for, and how often."""

import socket
import threading
import unittest
from unittest import mock

from tests.support import LOGIN, FleetCase, pepfleet

WHOAMI = ("GET", "/v1/donor/whoami")


class RetryTest(FleetCase):
    def test_a_get_answered_502_503_and_504_gets_its_answer_on_the_fourth_attempt_after_short_waits(self):
        self.broker.fail[WHOAMI] = [502, 503, 504]
        statuses = []
        with mock.patch.object(pepfleet, "RETRY_WAITS", (1, 2, 4)), mock.patch("time.sleep") as sleep:
            answer = pepfleet.request(*WHOAMI, statuses=statuses)
        self.assertEqual(answer["login"], LOGIN)
        self.assertEqual(statuses, [502, 503, 504, 200])
        self.assertEqual([call.args for call in sleep.call_args_list], [(1,), (2,), (4,)])

    def test_a_get_answered_503_four_times_is_the_last_answers_error(self):
        self.broker.fail[WHOAMI] = [503, 503, 503, 503]
        with self.assertRaises(pepfleet.BrokerError) as raised:
            pepfleet.request(*WHOAMI)
        self.assertEqual((raised.exception.status, raised.exception.retry_after), (503, None))
        self.assertEqual(len(self.broker.seen(*WHOAMI)), 4)

    def test_an_answer_that_names_a_wait_is_not_asked_again_and_its_error_holds_the_seconds(self):
        for answers in ([(503, "600")], [502, (504, "600")], [(429, "600")]):
            with self.subTest(answers=answers):
                self.broker.requests.clear()
                self.broker.fail[WHOAMI] = list(answers)
                with self.assertRaises(pepfleet.BrokerError) as raised:
                    pepfleet.request(*WHOAMI)
                self.assertEqual(raised.exception.retry_after, 600)
                self.assertEqual(len(self.broker.seen(*WHOAMI)), len(answers))

    def test_a_retry_after_that_names_no_seconds_to_wait_leaves_the_retries_as_they_are(self):
        for value, read in (("", None), ("-5", None), ("1.5", None), ("soon", None), ("1234567", None),
                            ("Wed, 21 Oct 2026 07:28:00 GMT", None), ("0", 0)):
            with self.subTest(value=value):
                self.broker.requests.clear()
                self.broker.fail[WHOAMI] = [(503, value)] * 4
                with self.assertRaises(pepfleet.BrokerError) as raised:
                    pepfleet.request(*WHOAMI)
                self.assertEqual(raised.exception.retry_after, read)
                self.assertEqual(len(self.broker.seen(*WHOAMI)), 4)

    def test_a_refusal_cut_off_in_its_body_keeps_the_wait_it_named(self):
        def answer(listener):
            connection, _ = listener.accept()
            with connection:
                connection.recv(65536)
                connection.sendall(b"HTTP/1.1 503 Service Unavailable\r\nRetry-After: 600\r\n"
                                   b"Content-Length: 100\r\n\r\n{\"error\": \"no")

        with socket.create_server(("127.0.0.1", 0)) as listener:
            listener.settimeout(10)
            server = threading.Thread(target=answer, args=(listener,))
            server.start()
            url = f"http://127.0.0.1:{listener.getsockname()[1]}"
            with mock.patch.object(pepfleet, "broker_url", return_value=url), \
                    self.assertRaises(pepfleet.BrokerError) as raised:
                pepfleet.request(*WHOAMI)
            server.join()
        self.assertEqual((raised.exception.status, raised.exception.retry_after), (503, 600))

    def test_no_4xx_and_no_500_is_asked_again(self):
        for status in (400, 403, 404, 409, 429, 500):
            with self.subTest(status=status):
                self.broker.requests.clear()
                self.broker.fail[WHOAMI] = [status]
                with self.assertRaises(pepfleet.BrokerError) as raised:
                    pepfleet.request(*WHOAMI, retry=True)
                self.assertEqual(raised.exception.status, status)
                self.assertEqual(len(self.broker.seen(*WHOAMI)), 1)

    def test_a_post_a_put_and_a_delete_are_asked_once_unless_they_opt_in(self):
        for method, path in (("POST", "/v1/donor/token"), ("PUT", "/v1/donor/claims/7"),
                             ("DELETE", "/v1/donor/claims/7")):
            with self.subTest(method=method):
                self.broker.fail[(method, path)] = [503]
                with self.assertRaises(pepfleet.BrokerError):
                    pepfleet.request(method, path, {"kind": "github"} if method == "POST" else None)
                self.assertEqual(len(self.broker.seen(method, path)), 1)

    def test_a_get_that_opts_out_is_asked_once(self):
        self.broker.fail[WHOAMI] = [503]
        with self.assertRaises(pepfleet.BrokerError):
            pepfleet.request(*WHOAMI, retry=False)
        self.assertEqual(len(self.broker.seen(*WHOAMI)), 1)

    def test_a_post_that_opts_in_is_asked_again(self):
        self.broker.fail[("POST", "/v1/donor/claims/7")] = [504]
        statuses = []
        answer = pepfleet.request("POST", "/v1/donor/claims/7", retry=True, statuses=statuses)
        self.assertEqual((answer["result"], statuses), ("created", [504, 201]))


if __name__ == "__main__":
    unittest.main()
