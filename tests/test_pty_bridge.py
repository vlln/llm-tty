import unittest
from unittest.mock import patch

from llm_tty.pty_bridge import PTYBridge


class PTYBridgeTest(unittest.TestCase):
    def test_send_text_records_submitted_newline_in_tty_input_event(self) -> None:
        events: list[tuple[str, dict[str, object]]] = []
        bridge = PTYBridge(command=["/bin/sh"], event_writer=lambda event_type, data: events.append((event_type, data)))
        bridge.master_fd = 123

        with patch("llm_tty.pty_bridge.os.write") as mock_write:
            bridge.send_text("exit()")

        mock_write.assert_called_once_with(123, b"exit()\n")
        self.assertEqual(len(events), 1)
        event_type, data = events[0]
        self.assertEqual(event_type, "tty.input")
        self.assertEqual(data["raw_text"], "exit()\r\n")
        self.assertEqual(data["text"], "exit()\n")


if __name__ == "__main__":
    unittest.main()
