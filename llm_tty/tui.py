from __future__ import annotations

import codecs
import curses
import queue
import re
import textwrap
import time
import unicodedata
from pathlib import Path


ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")


class TUI:
    def __init__(self, session_id: str, tty_log_path: Path) -> None:
        self.session_id = session_id
        self.tty_log_path = tty_log_path
        self._events: "queue.Queue[tuple[str, str, str]]" = queue.Queue()
        self._answers: "queue.Queue[str]" = queue.Queue()
        self._lines: list[tuple[str, str, str]] = []
        self._stream_text = ""
        self._stream_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._stream_offset = 0
        self._status = "awaiting-prompt"
        self._activity = "idle"
        self._prompt = ""
        self._input_buffer = ""
        self._display_mode = "dialog"
        self._running = True

    def post(self, kind: str, payload: str = "") -> None:
        self._events.put((kind, "", payload))

    def post_message(self, role: str, payload: str) -> None:
        self._events.put(("message", role, payload))

    def wait_for_user_turn(self, prompt: str) -> str:
        self.post("input", prompt)
        return self._answers.get()

    def run(self) -> bool:
        try:
            curses.wrapper(self._main)
            return True
        except KeyboardInterrupt:
            return False

    def stop(self) -> None:
        self.post("stop", "")

    def _main(self, stdscr: curses.window) -> None:
        curses.set_escdelay(25)
        if curses.has_colors():
            curses.start_color()
            try:
                curses.use_default_colors()
            except curses.error:
                pass
            curses.init_pair(1, curses.COLOR_CYAN, -1)
            curses.init_pair(2, curses.COLOR_GREEN, -1)
            curses.init_pair(3, curses.COLOR_YELLOW, -1)
            curses.init_pair(4, curses.COLOR_MAGENTA, -1)
            curses.init_pair(5, curses.COLOR_BLUE, -1)
            curses.init_pair(6, curses.COLOR_RED, -1)
            curses.init_pair(7, curses.COLOR_WHITE, -1)
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        stdscr.keypad(True)
        stdscr.timeout(50)

        while self._running:
            self._drain_events()
            self._refresh_stream_log()
            self._render(stdscr)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            self._handle_key(key)

    def _drain_events(self) -> None:
        while True:
            try:
                kind, role, payload = self._events.get_nowait()
            except queue.Empty:
                return
            if kind == "message":
                self._append_message(role, payload)
            elif kind == "status":
                self._status = payload
            elif kind == "activity":
                self._activity = payload
            elif kind == "input":
                self._prompt = payload
                self._input_buffer = ""
            elif kind == "stop":
                self._running = False

    def _render(self, stdscr: curses.window) -> None:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        output_height = max(3, height - 4)
        header = f"llm-tty session {self.session_id} | {self._display_mode} | {self._status} {self._activity_indicator()}"
        stdscr.addnstr(0, 0, header, width - 1)
        stdscr.hline(1, 0, ord("-"), max(1, width - 1))

        if self._display_mode == "stream":
            self._render_stream(stdscr, height, width, output_height)
        else:
            self._render_dialog(stdscr, height, width, output_height)

        stdscr.hline(height - 2, 0, ord("-"), max(1, width - 1))
        if self._prompt:
            input_line = f"input> {self._input_buffer}"
        else:
            input_line = "agent running; input locked"
        stdscr.addnstr(height - 1, 0, input_line, width - 1)
        stdscr.move(height - 1, min(display_width(input_line), max(0, width - 1)))
        stdscr.refresh()

    def _render_dialog(self, stdscr: curses.window, height: int, width: int, output_height: int) -> None:
        wrapped_lines: list[tuple[str, str, str]] = []
        for role, kind, text in self._lines[-400:]:
            if kind == "header":
                indent = 0
            elif role == "user":
                indent = 2
            elif role == "assistant":
                indent = 4
            elif role == "shell":
                indent = 6
            else:
                indent = 0
            available = max(1, width - 1 - indent)
            parts = textwrap.wrap(text, width=available) or [""]
            for part in parts:
                wrapped_lines.append((role, kind, part))
        visible = wrapped_lines[-(output_height - 2) :]
        for idx, (role, kind, line) in enumerate(visible, start=2):
            if idx >= height - 2:
                break
            if kind == "header":
                indent = 0
            elif role == "user":
                indent = 2
            elif role == "assistant":
                indent = 4
            elif role == "shell":
                indent = 6
            else:
                indent = 0
            if role == "shell" and line[:2] in {"│ ", "└ "}:
                stdscr.addnstr(idx, indent, line[:2], 2, curses.color_pair(7))
                if kind == "shell":
                    color = curses.color_pair(1)
                elif kind == "header":
                    color = curses.color_pair(5) | curses.A_BOLD
                elif role == "user":
                    color = curses.color_pair(7)
                elif role == "assistant":
                    color = curses.color_pair(7) | curses.A_DIM
                elif role == "error":
                    color = curses.color_pair(6)
                else:
                    color = curses.A_NORMAL
                stdscr.addnstr(
                    idx,
                    indent + 2,
                    line[2:],
                    max(1, width - 1 - indent - 2),
                    color,
                )
            else:
                if kind == "header":
                    if role == "user":
                        color = curses.color_pair(2)
                    elif role in {"assistant", "shell"}:
                        color = curses.color_pair(5) | curses.A_BOLD
                    elif role == "error":
                        color = curses.color_pair(6)
                    else:
                        color = curses.A_NORMAL
                elif kind == "shell":
                    color = curses.color_pair(1)
                elif role == "user":
                    color = curses.color_pair(7)
                elif role == "assistant":
                    color = curses.color_pair(7) | curses.A_DIM
                elif role == "error":
                    color = curses.color_pair(6)
                else:
                    color = curses.A_NORMAL
                stdscr.addnstr(idx, indent, line, max(1, width - 1 - indent), color)

    def _render_stream(self, stdscr: curses.window, height: int, width: int, output_height: int) -> None:
        wrapped_lines: list[str] = []
        for line in self._stream_text.splitlines()[-400:]:
            parts = textwrap.wrap(line, width=max(1, width - 1)) or [""]
            wrapped_lines.extend(parts)
        visible = wrapped_lines[-(output_height - 2) :]
        for idx, line in enumerate(visible, start=2):
            if idx >= height - 2:
                break
            stdscr.addnstr(idx, 0, line, width - 1, curses.color_pair(7))

    def _handle_key(self, key: object) -> None:
        if key == "\x0f":
            self._display_mode = "stream" if self._display_mode == "dialog" else "dialog"
            return
        if not self._prompt:
            return
        if key in ("\n", "\r", curses.KEY_ENTER):
            self._answers.put(self._input_buffer)
            self._prompt = ""
            self._input_buffer = ""
            return
        if key in ("\b", "\x7f", curses.KEY_BACKSPACE):
            self._input_buffer = self._input_buffer[:-1]
            return
        if isinstance(key, str) and key.isprintable():
            self._input_buffer += key

    def _append_message(self, role: str, payload: str) -> None:
        if not payload.strip():
            return
        merged_shell = role == "shell" and self._should_merge_with_previous()
        if merged_shell:
            self._trim_trailing_spacer()
        if role == "user":
            title = "User>"
        elif role in {"assistant", "shell"}:
            title = "Agent>"
        elif role == "error":
            title = "Error"
        else:
            title = ""
        if title and not merged_shell:
            self._lines.append((role, "header", title))
        lines = payload.splitlines() or [""]
        if role == "shell":
            for index, line in enumerate(lines):
                prefix = "└ " if index == len(lines) - 1 else "│ "
                self._lines.append((role, "shell", f"{prefix}{line}"))
        else:
            for line in lines:
                self._lines.append((role, "body", line))
        self._lines.append(("spacer", "spacer", ""))

    def _should_merge_with_previous(self) -> bool:
        for role, _, _ in reversed(self._lines):
            if role == "spacer":
                continue
            return role in {"assistant", "shell"}
        return False

    def _trim_trailing_spacer(self) -> None:
        while self._lines and self._lines[-1][0] == "spacer":
            self._lines.pop()

    def _activity_indicator(self) -> str:
        if self._activity == "idle":
            return ""
        frames = {
            "tty": ".oO0Oo.",
            "bash": ".oO0Oo.",
            "llm": "-\\|/",
            "user": "WAIT",
        }
        raw = frames.get(self._activity, "-\\|/")
        if self._activity == "user":
            return raw
        index = int(time.monotonic() * 8) % len(raw)
        return raw[index]

    def _refresh_stream_log(self) -> None:
        if not self.tty_log_path.exists():
            return
        size = self.tty_log_path.stat().st_size
        if size < self._stream_offset:
            self._stream_offset = 0
            self._stream_text = ""
            self._stream_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        if size == self._stream_offset:
            return
        with self.tty_log_path.open("rb") as fh:
            fh.seek(self._stream_offset)
            chunk = fh.read()
        self._stream_offset = size
        if not chunk:
            return
        self._stream_text += sanitize_tty_text(self._stream_decoder.decode(chunk))


def display_width(text: str) -> int:
    width = 0
    for char in text:
        if unicodedata.combining(char):
            continue
        if unicodedata.east_asian_width(char) in {"F", "W"}:
            width += 2
        else:
            width += 1
    return width


def sanitize_tty_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = ANSI_OSC_RE.sub("", text)
    return ANSI_CSI_RE.sub("", text)
