import unittest

from llm_tty.tui import format_reply_buffer


class FormatReplyBufferTest(unittest.TestCase):
    def test_empty_buffer_shows_prompt_prefix(self) -> None:
        self.assertEqual(format_reply_buffer(""), "> ")

    def test_multiline_buffer_keeps_following_lines_aligned(self) -> None:
        self.assertEqual(
            format_reply_buffer("first line\nsecond line\n"),
            "> first line\n  second line\n  ",
        )


if __name__ == "__main__":
    unittest.main()
