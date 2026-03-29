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

    def test_strip_submit_echo_removes_leading_terminal_newline_once(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"])
        bridge._pending_submit_echo = True

        stripped = bridge._strip_submit_echo(b"\x1b[?2004l\r\r\nresult\r\n")

        self.assertEqual(stripped, b"result\r\n")
        self.assertFalse(bridge._pending_submit_echo)

    def test_strip_submit_echo_is_not_used_for_control_bytes(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"])
        bridge._pending_submit_echo = False

        stripped = bridge._strip_submit_echo(b"\x03")

        self.assertEqual(stripped, b"\x03")


if __name__ == "__main__":
    unittest.main()
