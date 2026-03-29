import unittest

from llm_tty.tui import clear_reply_lines, count_reply_lines, format_reply_buffer, render_visible_input, rewind_reply_block


class FormatReplyBufferTest(unittest.TestCase):
    def test_empty_buffer_shows_prompt_prefix(self) -> None:
        self.assertEqual(format_reply_buffer(""), "> ")

    def test_multiline_buffer_keeps_following_lines_aligned(self) -> None:
        self.assertEqual(
            format_reply_buffer("first line\nsecond line\n"),
            "> first line\n  second line\n  ",
        )

    def test_count_reply_lines_tracks_trailing_newline(self) -> None:
        self.assertEqual(count_reply_lines("first line\nsecond line\n"), 3)

    def test_clear_reply_lines_only_clears_rendered_block(self) -> None:
        self.assertEqual(
            clear_reply_lines(3),
            "\r\x1b[2K\n\r\x1b[2K\n\r\x1b[2K\x1b[1G",
        )

    def test_rewind_reply_block_stays_within_reply_region(self) -> None:
        self.assertEqual(rewind_reply_block(1), "\r")
        self.assertEqual(rewind_reply_block(3), "\r\x1b[2A\r")

    def test_render_visible_input_appends_submit_newline(self) -> None:
        self.assertEqual(render_visible_input('exit()'), 'exit()\n')

    def test_render_visible_input_keeps_control_input_compact(self) -> None:
        self.assertEqual(render_visible_input('\x03'), '^C')


if __name__ == "__main__":
    unittest.main()
