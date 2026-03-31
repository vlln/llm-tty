import unittest
from queue import Queue
from unittest.mock import patch

from llm_tty.tell_server import TellHub
from llm_tty.tui import TUI, reset_reply_block


class TUITest(unittest.TestCase):
    def test_render_reply_buffer_formats_first_and_following_lines(self) -> None:
        ui = TUI(session_id="session-1", event_queue=Queue(), tell_hub=TellHub())

        with patch("llm_tty.tui.os.write") as mock_write:
            ui._render_reply_buffer(1, "first line\nsecond line\n")

        mock_write.assert_called_once_with(1, b"> first line\n  second line\n  ")
        self.assertEqual(ui._reply_rendered_lines, 3)

    def test_clear_reply_buffer_resets_rendered_state(self) -> None:
        ui = TUI(session_id="session-1", event_queue=Queue(), tell_hub=TellHub())
        ui._reply_rendered_lines = 2

        with patch("llm_tty.tui.os.write") as mock_write:
            ui._clear_reply_buffer(1)

        mock_write.assert_called_once_with(1, reset_reply_block(2).encode("utf-8"))
        self.assertEqual(ui._reply_rendered_lines, 0)

    def test_runtime_error_event_is_rendered_to_terminal(self) -> None:
        ui = TUI(session_id="session-1", event_queue=Queue(), tell_hub=TellHub())

        with patch("llm_tty.tui.os.write") as mock_write:
            ui._apply_event(1, {"type": "runtime.error", "data": {"text": "LLM request failed"}})

        mock_write.assert_called_once_with(1, b"\n[llm-tty] runtime error: LLM request failed\n")


if __name__ == "__main__":
    unittest.main()
