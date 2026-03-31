import threading
import unittest
from pathlib import Path
import tempfile
from unittest.mock import Mock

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

    def test_send_payload_ignores_broken_pipe(self) -> None:
        server = object.__new__(TellServer)
        server.hub = TellHub()
        server.control_client = None
        handler_cls = server._build_handler()
        handler = object.__new__(handler_cls)
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()

        class BrokenWriter:
            def write(self, payload: bytes) -> None:
                raise BrokenPipeError(32, "broken pipe")

        handler.wfile = BrokenWriter()

        handler._send_payload(b"reply\n")

        handler.send_response.assert_called_once()
        handler.send_header.assert_any_call("Content-Type", "text/plain; charset=utf-8")
        handler.send_header.assert_any_call("Content-Length", str(len(b"reply\n")))
        handler.end_headers.assert_called_once()


if __name__ == "__main__":
    unittest.main()
