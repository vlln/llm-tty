import unittest

from llm_tty.tui import format_reply_buffer, reply_line_count, reset_reply_block


class FormatReplyBufferTest(unittest.TestCase):
    def test_empty_buffer_shows_prompt_prefix(self) -> None:
        self.assertEqual(format_reply_buffer(""), "> ")

    def test_multiline_buffer_keeps_following_lines_aligned(self) -> None:
        self.assertEqual(
            format_reply_buffer("first line\nsecond line\n"),
            "> first line\n  second line\n  ",
        )

    def test_reply_line_count_tracks_trailing_newline(self) -> None:
        self.assertEqual(reply_line_count("first line\nsecond line\n"), 3)

    def test_reset_reply_block_only_clears_rendered_block(self) -> None:
        self.assertEqual(
            reset_reply_block(3),
            "\r\x1b[2K\n\r\x1b[2K\n\r\x1b[2K\x1b[1G\x1b[2A\r",
        )
        self.assertEqual(reset_reply_block(1), "\r\x1b[2K\x1b[1G")


if __name__ == "__main__":
    unittest.main()
