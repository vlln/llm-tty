import threading
import unittest
from pathlib import Path
import tempfile
import urllib.parse
import urllib.request

from llm_tty.tell_server import TellHub, TellServer
from llm_tty.turn_control import TurnControlClient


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

    def test_turn_control_client_ignores_closed_socket(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            client = TurnControlClient(str(Path(tmpdir) / "missing.sock"))
            client.pause_turn()
            client.resume_turn()
            client.shutdown()

    def test_tell_server_replies_over_http(self) -> None:
        server = TellServer(TellHub(), port=0, request_reply=lambda message: f"reply:{message}")
        server.start()
        try:
            request = urllib.request.Request(
                f"http://127.0.0.1:{server.port}",
                data=urllib.parse.urlencode({"tell": "hello"}).encode("utf-8"),
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=2) as response:
                body = response.read().decode("utf-8")
        finally:
            server.close()

        self.assertEqual(body, "reply:hello\n")


if __name__ == "__main__":
    unittest.main()
