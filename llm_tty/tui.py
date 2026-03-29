from __future__ import annotations

import base64
import codecs
import curses
import json
import os
import queue
import select
import sys
import termios
import textwrap
import time
import tty
import unicodedata
from pathlib import Path


OWNER_LABELS = {
    "assistant": "LLM",
    "user": "USR",
    "tty": "TTY",
    "error": "ERR",
}


class TUI:
    def __init__(self, session_id: str, stream_path: Path) -> None:
        self.session_id = session_id
        self.stream_path = stream_path
        self._events: "queue.Queue[tuple[str, str, str]]" = queue.Queue()
        self._answers: "queue.Queue[str]" = queue.Queue()
        self._lines: list[tuple[str, str, str]] = []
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
            self._drain_events()
            self._render_dialog_screen(stdscr)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            self._handle_dialog_key(key)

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

    def _render_dialog_screen(self, stdscr: curses.window) -> None:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        output_height = max(3, height - 4)
        header = f"llm-tty session {self.session_id} | dialog | {self._status} {self._activity_indicator()}"
        stdscr.addnstr(0, 0, header, width - 1)
        stdscr.hline(1, 0, ord("-"), max(1, width - 1))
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
                stdscr.addnstr(idx, indent + 2, line[2:], max(1, width - 1 - indent - 2), color)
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

    def _run_stream_mode(self, stdscr: curses.window) -> None:
        stdin_fd = sys.stdin.fileno()
        stdout_fd = sys.stdout.fileno()
        saved_mode = termios.tcgetattr(stdin_fd)
        input_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        offset = 0
        line_start = True

        curses.def_prog_mode()
        curses.endwin()
        tty.setraw(stdin_fd)

        try:
            os.write(stdout_fd, b"\x1b[2J\x1b[H")
            offset, line_start = self._flush_stream_events(stdout_fd, offset, line_start)
            while self._running and self._display_mode == "stream":
                self._drain_events()
                offset, line_start = self._flush_stream_events(stdout_fd, offset, line_start)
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
                        answer = self._input_buffer
                        self._append_stream_event("user", f"{answer}\r\n".encode("utf-8"))
                        self._answers.put(answer)
                        self._prompt = ""
                        self._input_buffer = ""
                        input_decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
                        continue
                    if byte in {0x08, 0x7F}:
                        if self._input_buffer:
                            self._input_buffer = self._input_buffer[:-1]
                        continue
                    char = input_decoder.decode(bytes([byte]), final=False)
                    if char:
                        self._input_buffer += char
        finally:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)
            curses.reset_prog_mode()
            stdscr.keypad(True)
            stdscr.timeout(50)
            stdscr.erase()
            stdscr.refresh()

    def _flush_stream_events(self, stdout_fd: int, offset: int, line_start: bool) -> tuple[int, bool]:
        if not self.stream_path.exists():
            return offset, line_start
        size = self.stream_path.stat().st_size
        if size < offset:
            offset = 0
        if size == offset:
            return offset, line_start
        with self.stream_path.open("rb") as fh:
            fh.seek(offset)
            raw = fh.read()
        offset = size
        for line in raw.splitlines():
            if not line.strip():
                continue
            record = json.loads(line.decode("utf-8"))
            owner = record["owner"]
            data = base64.b64decode(record["data"])
            line_start = self._write_stream_event(stdout_fd, owner, data, line_start)
        return offset, line_start

    def _write_stream_event(self, stdout_fd: int, owner: str, data: bytes, line_start: bool) -> bool:
        prefix = f"{OWNER_LABELS.get(owner, owner[:3].upper()):>3} │ ".encode("utf-8")
        for byte in data:
            if line_start:
                os.write(stdout_fd, prefix)
                line_start = False
            os.write(stdout_fd, bytes([byte]))
            if byte == 0x0A:
                line_start = True
        return line_start

    def _handle_dialog_key(self, key: object) -> None:
        if key == "\x0f":
            self._display_mode = "stream"
            return
        if not self._prompt:
            return
        if key in ("\n", "\r", curses.KEY_ENTER):
            answer = self._input_buffer
            self._answers.put(answer)
            self._append_stream_event("user", f"{answer}\r\n".encode("utf-8"))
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

    def _append_stream_event(self, owner: str, data: bytes) -> None:
        if not data:
            return
        record = {
            "owner": owner,
            "data": base64.b64encode(data).decode("ascii"),
        }
        with self.stream_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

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
