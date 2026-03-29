import threading
import unittest

from llm_tty.tell_server import TellHub


class TellHubTest(unittest.TestCase):
    def test_request_reply_round_trip_uses_request_object(self) -> None:
        hub = TellHub()
        result: dict[str, str] = {}

        def worker() -> None:
            result["reply"] = hub.request_reply("hello")

        thread = threading.Thread(target=worker)
        thread.start()
        request = None
        while request is None:
            request = hub.next_request()
        self.assertEqual(request.message, "hello")

        hub.submit_reply(request, "world")
        thread.join(timeout=1)

        self.assertEqual(result["reply"], "world")


if __name__ == "__main__":
    unittest.main()
