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
        self.assertTrue(bridge._pending_submit_echo)

    def test_send_bytes_does_not_mark_submit_echo(self) -> None:
        events: list[tuple[str, dict[str, object]]] = []
        bridge = PTYBridge(command=["/bin/sh"], event_writer=lambda event_type, data: events.append((event_type, data)))
        bridge.master_fd = 123

        with patch("llm_tty.pty_bridge.os.write") as mock_write:
            bridge.send_bytes(b"\x03")

        mock_write.assert_called_once_with(123, b"\x03")
        self.assertEqual(events[0][1]["raw_text"], "\x03")
        self.assertFalse(bridge._pending_submit_echo)

    def test_read_frame_strips_submit_echo_prefix_on_first_chunk(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"], idle_timeout_ms=200, max_frame_ms=1000)
        bridge.master_fd = 123
        bridge._pending_submit_echo = True

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch("llm_tty.pty_bridge.select.select", side_effect=[([123], [], []), ([], [], [])]),
            patch("llm_tty.pty_bridge.os.read", return_value=b"\x1b[?2004l\r\r\nresult\r\n"),
            patch.object(bridge, "_process_exited", return_value=False),
        ):
            frame = bridge.read_frame()

        self.assertEqual(frame.text, "result\n")
        self.assertEqual(frame.reason, "idle")
        self.assertFalse(bridge._pending_submit_echo)

    def test_read_frame_returns_boundary_before_idle_when_checker_matches(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"], idle_timeout_ms=200, max_frame_ms=1000)
        bridge.master_fd = 123

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch("llm_tty.pty_bridge.select.select", return_value=([123], [], [])),
            patch("llm_tty.pty_bridge.os.read", return_value=b"[llm-tty]$ "),
        ):
            frame = bridge.read_frame(boundary_checker=lambda text: "[llm-tty]$ " if text.endswith("[llm-tty]$ ") else "")

        self.assertEqual(frame.text, "[llm-tty]$ ")
        self.assertEqual(frame.reason, "boundary")
        self.assertEqual(frame.boundary, "[llm-tty]$ ")


if __name__ == "__main__":
    unittest.main()
