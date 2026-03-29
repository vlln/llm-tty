from __future__ import annotations

import curses
import json
import os
import select
import sys
import termios
import textwrap
import time
import tty
import unicodedata
from pathlib import Path
from queue import Queue


class TUI:
    def __init__(self, session_id: str, events_path: Path, answers: Queue[str]) -> None:
        self.session_id = session_id
        self.events_path = events_path
        self._answers = answers
        self._lines: list[tuple[str, str, str]] = []
        self._phase = "starting"
        self._prompt = ""
        self._input_buffer = ""
        self._display_mode = "dialog"
        self._running = True
        self._events_offset = 0
        self._stream_offset = 0
        self._stream_reply_echoes: list[str] = []
        self._assistant_executed = False
        self._control_reply_via_tty = False

    def run(self) -> bool:
        try:
            curses.wrapper(self._main)
            return True
        except KeyboardInterrupt:
            return False

    def stop(self) -> None:
        self._running = False

    def _main(self, stdscr: curses.window) -> None:
        curses.set_escdelay(25)
        if curses.has_colors():
            curses.start_color()
            try:
                curses.use_default_colors()
            except curses.error:
                pass
            curses.init_pair(1, curses.COLOR_CYAN, -1)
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
            if self._display_mode == "stream":
                self._run_stream_mode(stdscr)
                continue
            self._poll_events()
            self._render_dialog_screen(stdscr)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            self._handle_dialog_key(key)

    def _poll_events(self) -> None:
        if not self.events_path.exists():
            return
        size = self.events_path.stat().st_size
        if size < self._events_offset:
            self._events_offset = 0
        if size == self._events_offset:
            return
        with self.events_path.open("rb") as fh:
            fh.seek(self._events_offset)
            data = fh.read()
        self._events_offset = size
        for raw_line in data.splitlines():
            if not raw_line.strip():
                continue
            self._apply_event(json.loads(raw_line.decode("utf-8")))

    def _apply_event(self, event: dict[str, object]) -> None:
        event_type = str(event["type"])
        data = event["data"]
        if not isinstance(data, dict):
            return
        if event_type == "assistant.output":
            self._assistant_executed = False
            self._append_message("assistant", str(data.get("text", "")))
        elif event_type == "runtime.error":
            self._append_message("error", str(data.get("text", "")))
        elif event_type == "tty.input":
            self._assistant_executed = True
        elif event_type == "tty.output":
            self._append_message("shell", str(data.get("text", "")))
        elif event_type == "control.ask_user":
            self._control_reply_via_tty = self._assistant_executed
            self._prompt = str(data.get("text", ""))
            self._input_buffer = ""
        elif event_type == "control.user_reply":
            if not self._control_reply_via_tty:
                self._append_message("shell", str(data.get("text", "")))
            self._prompt = ""
            self._input_buffer = ""
        elif event_type == "phase.changed":
            self._phase = str(data.get("name", self._phase))
        elif event_type == "session.ended":
            self._phase = str(data.get("phase", self._phase))
            self._running = False

    def _render_dialog_screen(self, stdscr: curses.window) -> None:
        height, width = stdscr.getmaxyx()
        output_height = max(3, height - 2)
        header = f"llm-tty session {self.session_id} | dialog | {self._phase} {self._activity_indicator()}"
        stdscr.move(0, 0)
        stdscr.clrtoeol()
        stdscr.addnstr(0, 0, header, width - 1)
        stdscr.hline(1, 0, ord("-"), max(1, width - 1))
        cursor_row, cursor_col = self._render_dialog(stdscr, height, width, output_height)
        for row in range(cursor_row + 1, height):
            stdscr.move(row, 0)
            stdscr.clrtoeol()
        stdscr.move(cursor_row, min(cursor_col, max(0, width - 1)))
        stdscr.refresh()

    def _render_dialog(self, stdscr: curses.window, height: int, width: int, output_height: int) -> tuple[int, int]:
        wrapped_lines: list[tuple[str, str, str]] = []
        for role, kind, text in self._lines[-400:]:
            indent = 0 if kind == "header" else 4 if role == "assistant" else 6 if role == "shell" else 0
            available = max(1, width - 1 - indent)
            parts = textwrap.wrap(text, width=available) or [""]
            for part in parts:
                wrapped_lines.append((role, kind, part))
        prompt_start: int | None = None
        if self._prompt:
            prompt_start = len(wrapped_lines)
            prompt_text = self._input_buffer
            available = max(1, width - 1 - 6)
            parts = textwrap.wrap(prompt_text, width=available) or [""]
            for index, part in enumerate(parts):
                prefix = "└ " if index == len(parts) - 1 else "│ "
                wrapped_lines.append(("shell", "shell", f"{prefix}{part}"))
        visible = wrapped_lines[-(output_height - 2) :]
        prompt_row = min(height - 1, len(visible) + 1)
        prompt_col = 0
        for idx, (role, kind, line) in enumerate(visible, start=2):
            if idx >= height - 2:
                break
            stdscr.move(idx, 0)
            stdscr.clrtoeol()
            absolute_index = len(wrapped_lines) - len(visible) + (idx - 2)
            indent = 0 if kind == "header" else 4 if role == "assistant" else 6 if role == "shell" else 0
            if role == "shell" and line[:2] in {"│ ", "└ "}:
                stdscr.addnstr(idx, indent, line[:2], 2, curses.color_pair(7))
                stdscr.addnstr(idx, indent + 2, line[2:], max(1, width - 1 - indent - 2), curses.color_pair(1))
            else:
                color = curses.A_NORMAL
                if kind == "header":
                    color = curses.color_pair(5) | curses.A_BOLD
                elif role == "shell":
                    color = curses.color_pair(1)
                elif role == "assistant":
                    color = curses.color_pair(7) | curses.A_DIM
                elif role == "error":
                    color = curses.color_pair(6)
                stdscr.addnstr(idx, indent, line, max(1, width - 1 - indent), color)
            if self._prompt and prompt_start is not None and absolute_index >= prompt_start:
                prompt_row = idx
                prompt_col = indent + 2 + display_width(line[2:]) if line[:2] in {"│ ", "└ "} else indent + display_width(line)
        if not visible:
            for row in range(2, height):
                stdscr.move(row, 0)
                stdscr.clrtoeol()
            return 2, 0
        return prompt_row, prompt_col
    def _run_stream_mode(self, stdscr: curses.window) -> None:
        stdin_fd = sys.stdin.fileno()
        stdout_fd = sys.stdout.fileno()
        saved_mode = termios.tcgetattr(stdin_fd)
        offset = self._stream_offset

        curses.def_prog_mode()
        curses.endwin()
        tty.setraw(stdin_fd)

        try:
            offset = self._flush_events(stdout_fd, offset)
            while self._running and self._display_mode == "stream":
                self._poll_events()
                offset = self._flush_events(stdout_fd, offset)
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                if not data:
                    continue
                for byte in data:
                    if byte == 0x0F:
                        self._display_mode = "dialog"
                        break
                    if not self._prompt:
                        continue
                    if byte in {0x0D, 0x0A}:
                        self._answers.put(self._input_buffer)
                        self._prompt = ""
                        self._input_buffer = ""
                        continue
                    if byte in {0x08, 0x7F}:
                        if self._input_buffer:
                            self._input_buffer = self._input_buffer[:-1]
                        continue
                    if 32 <= byte <= 126 or byte >= 128:
                        char = bytes([byte]).decode("utf-8", errors="ignore")
                        if not char:
                            continue
                        self._input_buffer += char
        finally:
            self._stream_offset = offset
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)
            curses.reset_prog_mode()
            stdscr.keypad(True)
            stdscr.timeout(50)
            stdscr.refresh()

    def _flush_events(self, stdout_fd: int, offset: int) -> int:
        if not self.events_path.exists():
            return offset
        size = self.events_path.stat().st_size
        if size < offset:
            offset = 0
        if size == offset:
            return offset
        with self.events_path.open("rb") as fh:
            fh.seek(offset)
            data = fh.read()
        for raw_line in data.splitlines():
            if not raw_line.strip():
                continue
            event = json.loads(raw_line.decode("utf-8"))
            if event["type"] not in {"tty.input", "tty.output", "control.user_reply"}:
                continue
            payload = event["data"]
            if not isinstance(payload, dict):
                continue
            chunk = render_stream_event(event["type"], payload, self._stream_reply_echoes)
            if chunk:
                os.write(stdout_fd, chunk)
        return size

    def _handle_dialog_key(self, key: object) -> None:
        if key == "\x0f":
            self._display_mode = "stream"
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
        title = "Agent>" if role in {"assistant", "shell"} else "Error" if role == "error" else ""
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
        if self._phase == "waiting-user":
            return "WAIT"
        if self._phase == "running-tty":
            raw = ".oO0Oo."
        elif self._phase == "running-llm":
            raw = "-\\|/"
        else:
            return ""
        index = int(time.monotonic() * 8) % len(raw)
        return raw[index]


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


def render_stream_event(event_type: str, data: dict[str, object], reply_echoes: list[str]) -> bytes:
    text = str(data.get("raw_text") or data.get("text") or "")
    if not text:
        return b""
    if event_type == "control.user_reply":
        reply_echoes.append(text)
        return f"{text}\r\n".encode("utf-8")
    if event_type == "tty.input":
        text = f"{render_visible_input(text)}\r\n"
    elif event_type == "tty.output":
        text = suppress_reply_echo(text, reply_echoes)
        if not text:
            return b""
    return text.encode("utf-8")


def render_visible_input(text: str) -> str:
    visible = text
    visible = visible.replace("\x03", "^C")
    visible = visible.replace("\x04", "^D")
    visible = visible.replace("\x1a", "^Z")
    return visible


def suppress_reply_echo(text: str, reply_echoes: list[str]) -> str:
    if not reply_echoes:
        return text
    reply = reply_echoes[0]
    for prefix in (f"{reply}\r\n", f"{reply}\n", reply):
        if text.startswith(prefix):
            reply_echoes.pop(0)
            return text[len(prefix):]
    return text
