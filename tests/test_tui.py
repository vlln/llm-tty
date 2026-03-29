import unittest

from llm_tty.tui import append_visible_text, build_screen_payload, format_reply_buffer, render_visible_input, stream_boundary, truncate_for_display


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

    def test_append_visible_text_can_bootstrap_from_empty_screen(self) -> None:
        self.assertEqual(
            append_visible_text([], "header\n"),
            ["header", ""],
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

    def test_build_screen_payload_positions_each_line_at_column_one(self) -> None:
        payload = build_screen_payload(["abc", "def"], 2, 10, input_buffer=None, show_cursor=False)
        self.assertIn("\x1b[1;1Habc\x1b[K", payload)
        self.assertIn("\x1b[2;1Hdef\x1b[K", payload)

    def test_build_screen_payload_places_input_cursor_at_bottom_line(self) -> None:
        payload = build_screen_payload(["body", "> he"], 2, 10, input_buffer="he", show_cursor=True)
        self.assertIn("\x1b[2;5H\x1b[?25h", payload)

    def test_overlay_is_expected_to_be_bottom_aligned(self) -> None:
        body_lines = ["line1"]
        rows = 3
        overlay_lines = format_reply_buffer("he").split("\n")
        body_height = rows - len(overlay_lines)
        visible_body = body_lines[-body_height:]
        body_padding = [""] * max(0, body_height - len(visible_body))
        screen_lines = visible_body + body_padding + overlay_lines
        self.assertEqual(screen_lines, ["line1", "", "> he"])


if __name__ == "__main__":
    unittest.main()
