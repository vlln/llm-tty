import unittest

from llm_tty.tui import (
    append_visible_text,
    build_screen_payload,
    format_reply_buffer,
    render_stream_text,
    render_visible_input,
    sanitize_output_for_display,
    stream_boundary,
    truncate_for_display,
)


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

    def test_sanitize_output_for_display_keeps_color_but_drops_mode_switches(self) -> None:
        raw = "\x1b[?2004h\x1b]0;title\x07\x1b[01;32muser\x1b[00m$ "
        self.assertEqual(sanitize_output_for_display(raw), "\x1b[01;32muser\x1b[00m$ ")

    def test_render_stream_text_uses_sanitized_output_raw_text(self) -> None:
        rendered = render_stream_text("tty.output", {"raw_text": "\x1b[?2004habc"})
        self.assertEqual(rendered, "abc")

    def test_build_screen_payload_positions_each_line_at_column_one(self) -> None:
        payload = build_screen_payload(["abc", "def"], 2, 10, input_buffer=None, input_start_row=None, show_cursor=False)
        self.assertIn("\x1b[1;1Habc\x1b[K", payload)
        self.assertIn("\x1b[2;1Hdef\x1b[K", payload)

    def test_build_screen_payload_places_input_cursor_at_input_row(self) -> None:
        payload = build_screen_payload(["body", "> he"], 2, 10, input_buffer="he", input_start_row=2, show_cursor=True)
        self.assertIn("\x1b[2;5H\x1b[?25h", payload)

    def test_input_overlay_follows_body_flow(self) -> None:
        body_lines = ["line1"]
        rows = 3
        input_lines = format_reply_buffer("he").split("\n")
        overlay_lines: list[str] = []
        body_height = rows - len(overlay_lines) - len(input_lines)
        visible_body = body_lines[-body_height:]
        screen_lines = visible_body + input_lines
        if len(screen_lines) < rows - len(overlay_lines):
            screen_lines.extend([""] * ((rows - len(overlay_lines)) - len(screen_lines)))
        screen_lines.extend(overlay_lines)
        self.assertEqual(screen_lines, ["line1", "> he", ""])


if __name__ == "__main__":
    unittest.main()
