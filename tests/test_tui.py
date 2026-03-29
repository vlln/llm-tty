import unittest

from llm_tty.tui import append_visible_text, format_reply_buffer, render_visible_input, stream_boundary, truncate_for_display


class TUITest(unittest.TestCase):
    def test_format_reply_buffer_keeps_following_lines_aligned(self) -> None:
        self.assertEqual(
            format_reply_buffer("first line\nsecond line\n"),
            "> first line\n  second line\n  ",
        )

    def test_append_visible_text_tracks_newlines(self) -> None:
        self.assertEqual(
            append_visible_text(["prompt$ "], "whoami\nvlln\n"),
            ["prompt$ whoami", "vlln", ""],
        )

    def test_append_visible_text_resets_line_on_carriage_return(self) -> None:
        self.assertEqual(
            append_visible_text(["prompt$ "], "\rnext"),
            ["next"],
        )

    def test_render_visible_input_shows_control_keys(self) -> None:
        self.assertEqual(render_visible_input("\x03"), "^C")

    def test_stream_boundary_prefixes_end_only(self) -> None:
        self.assertEqual(stream_boundary("begin", "sid"), "----- llm-tty begin: sid -----\n")
        self.assertEqual(stream_boundary("end", "sid"), "\n----- llm-tty end: sid -----\n")

    def test_truncate_for_display_limits_width(self) -> None:
        self.assertEqual(truncate_for_display("abcdef", 4), "abcd")


if __name__ == "__main__":
    unittest.main()
