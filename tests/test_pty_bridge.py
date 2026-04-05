import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from llm_tty.pty_bridge import PTYBridge
from llm_tty.turn_control import TurnControlClient


class PTYBridgeTest(unittest.TestCase):
    class _FakeControlClient:
        def __init__(self, payload: bytes) -> None:
            self.payload = payload
            self.closed = False

        def recv(self, size: int) -> bytes:
            data, self.payload = self.payload, b""
            return data

        def close(self) -> None:
            self.closed = True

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

    def test_send_bytes_records_control_input_event(self) -> None:
        events: list[tuple[str, dict[str, object]]] = []
        bridge = PTYBridge(command=["/bin/sh"], event_writer=lambda event_type, data: events.append((event_type, data)))
        bridge.master_fd = 123

        with patch("llm_tty.pty_bridge.os.write") as mock_write:
            bridge.send_bytes(b"\x03")

        mock_write.assert_called_once_with(123, b"\x03")
        self.assertEqual(events[0][1]["raw_text"], "\x03")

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
        self.assertEqual(frame.raw_text, "[llm-tty]$ ")

    def test_read_frame_preserves_raw_ansi_text_separately_from_normalized_text(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"], idle_timeout_ms=200, max_frame_ms=1000)
        bridge.master_fd = 123

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch("llm_tty.pty_bridge.select.select", return_value=([123], [], [])),
            patch("llm_tty.pty_bridge.os.read", return_value=b"\x1b[32muser@host\x1b[0m:~$ "),
        ):
            frame = bridge.read_frame(boundary_checker=lambda text: text if text.endswith(":~$ ") else "")

        self.assertEqual(frame.text, "user@host:~$ ")
        self.assertEqual(frame.raw_text, "\x1b[32muser@host\x1b[0m:~$ ")

    def test_read_frame_records_clean_text_alongside_raw_output(self) -> None:
        events: list[tuple[str, dict[str, object]]] = []
        bridge = PTYBridge(command=["/bin/sh"], event_writer=lambda event_type, data: events.append((event_type, data)))
        bridge.master_fd = 123

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch("llm_tty.pty_bridge.select.select", return_value=([123], [], [])),
            patch("llm_tty.pty_bridge.os.read", return_value=b"\x1b[32muser@host\x1b[0m:~$ "),
        ):
            bridge.read_frame(boundary_checker=lambda text: text if text.endswith(":~$ ") else "")

        self.assertEqual(events[0][0], "tty.output")
        self.assertEqual(events[0][1]["raw_text"], "\x1b[32muser@host\x1b[0m:~$ ")
        self.assertEqual(events[0][1]["clean_text"], "user@host:~$ ")

    def test_control_socket_shutdown_causes_eof(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            socket_path = str(Path(tmpdir) / "pty-control.sock")
            bridge = PTYBridge(command=["/bin/sh"], control_socket_path=socket_path)
            bridge.master_fd = 123
            bridge._start_control_server()
            TurnControlClient(socket_path).shutdown()

            with (
                patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
                patch("llm_tty.pty_bridge.select.select", side_effect=lambda handles, *_: (list(handles), [], [])),
            ):
                frame = bridge.read_frame()

            bridge.close()

        self.assertEqual(frame.reason, "eof")

    def test_consume_control_commands_drains_single_line_message(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"])
        client = self._FakeControlClient(b"pause_turn\n")
        bridge._control_clients = {client: bytearray()}

        state = bridge._consume_control_commands([client])

        self.assertEqual(state, "paused")
        self.assertEqual(bridge._pause_count, 1)
        self.assertEqual(bridge._control_clients[client], bytearray())

    def test_read_frame_keeps_environment_echo_in_output_stream(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"], idle_timeout_ms=200, max_frame_ms=1000)
        bridge.master_fd = 123

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch("llm_tty.pty_bridge.select.select", side_effect=[([123], [], []), ([], [], [])]),
            patch("llm_tty.pty_bridge.os.read", return_value=b'tell "startup"\r\n\x1b[?2004l\r'),
            patch.object(bridge, "_process_exited", return_value=False),
        ):
            frame = bridge.read_frame()

        self.assertEqual(frame.text, 'tell "startup"\n\n')
        self.assertEqual(frame.reason, "idle")

    def test_read_frame_waits_for_post_resume_output_before_idling_buffered_tell_echo(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"], idle_timeout_ms=200, max_frame_ms=1000)
        bridge.master_fd = 123
        pause_client = self._FakeControlClient(b"pause_turn\n")
        resume_client = self._FakeControlClient(b"resume_turn\n")
        bridge._control_clients = {pause_client: bytearray(), resume_client: bytearray()}

        with (
            patch("llm_tty.pty_bridge.time.monotonic", return_value=0.0),
            patch(
                "llm_tty.pty_bridge.select.select",
                side_effect=[
                    ([123], [], []),
                    ([pause_client], [], []),
                    ([resume_client], [], []),
                    ([123], [], []),
                ],
            ),
            patch(
                "llm_tty.pty_bridge.os.read",
                side_effect=[b'tell "startup"\r\n', b"user@host:~$ "],
            ),
            patch.object(bridge, "_process_exited", return_value=False),
        ):
            frame = bridge.read_frame(boundary_checker=lambda text: text if text.endswith(":~$ ") else "")

        self.assertEqual(frame.reason, "boundary")
        self.assertEqual(frame.boundary, 'tell "startup"\nuser@host:~$ ')
        self.assertEqual(frame.text, 'tell "startup"\nuser@host:~$ ')

    def test_start_does_not_disable_echo_on_child_tty(self) -> None:
        bridge = PTYBridge(command=["/bin/sh"])

        with (
            patch("llm_tty.pty_bridge.pty.fork", return_value=(0, 0)),
            patch("llm_tty.pty_bridge.os.execvpe", side_effect=SystemExit(0)) as mock_execvpe,
            patch("llm_tty.pty_bridge.termios.tcgetattr") as mock_tcgetattr,
            patch("llm_tty.pty_bridge.termios.tcsetattr") as mock_tcsetattr,
        ):
            with self.assertRaises(SystemExit):
                bridge.start()

        mock_execvpe.assert_called_once()
        mock_tcgetattr.assert_not_called()
        mock_tcsetattr.assert_not_called()


if __name__ == "__main__":
    unittest.main()
