from __future__ import annotations

import curses
import queue
import textwrap
import time
import unicodedata
from dataclasses import dataclass


@dataclass
class UIEvent:
    kind: str
    role: str = ""
    payload: str = ""


@dataclass
class DisplayLine:
    role: str
    text: str
    kind: str = "body"


class TUI:
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self._events: "queue.Queue[UIEvent]" = queue.Queue()
        self._answers: "queue.Queue[str]" = queue.Queue()
        self._lines: list[DisplayLine] = []
        self._status = "awaiting-prompt"
        self._activity = "idle"
        self._prompt = ""
        self._prompt_label = ""
        self._input_buffer = ""
        self._running = True

    def post(self, kind: str, payload: str = "") -> None:
        self._events.put(UIEvent(kind=kind, payload=payload))

    def post_message(self, role: str, payload: str) -> None:
        self._events.put(UIEvent(kind="message", role=role, payload=payload))

    def set_session_id(self, session_id: str) -> None:
        self.session_id = session_id

    def select_resume_session(self, session_ids: list[str]) -> str:
        self.post_message("status", "Available sessions:")
        for idx, session_id in enumerate(session_ids, start=1):
            self.post_message("status", f"{idx}. {session_id}")
        self.post("resume", "Enter session id")
        answer = self._answers.get().strip()
        if answer.isdigit():
            index = int(answer) - 1
            if 0 <= index < len(session_ids):
                return session_ids[index]
        return answer

    def wait_for_user_turn(self, prompt: str) -> str:
        self.post("tell", prompt)
        return self._answers.get()

    def run(self) -> None:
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
            self._render(stdscr)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            self._handle_key(key)

    def _drain_events(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            if event.kind == "message":
                self._append_message(event.role, event.payload)
            elif event.kind == "status":
                self._status = event.payload
            elif event.kind == "activity":
                self._activity = event.payload
            elif event.kind == "resume":
                self._prompt_label = "resume"
                self._prompt = event.payload
                self._input_buffer = ""
            elif event.kind == "tell":
                self._prompt_label = "tell"
                self._prompt = event.payload
                self._input_buffer = ""
            elif event.kind == "info":
                self._append_message("status", event.payload)
            elif event.kind == "stop":
                self._running = False

    def _render(self, stdscr: curses.window) -> None:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        output_height = max(3, height - 4)
        header = f"llm-tty session {self.session_id} | {self._status} {self._activity_indicator()}"
        stdscr.addnstr(0, 0, header, width - 1)
        stdscr.hline(1, 0, ord("-"), max(1, width - 1))

        wrapped_lines: list[tuple[str, str, str]] = []
        for line in self._lines[-400:]:
            indent = self._indent_for_line(line)
            available = max(1, width - 1 - indent)
            parts = textwrap.wrap(line.text, width=available) or [""]
            for part in parts:
                wrapped_lines.append((line.role, line.kind, part))
        visible = wrapped_lines[-(output_height - 2) :]
        for idx, (role, kind, line) in enumerate(visible, start=2):
            if idx >= height - 2:
                break
            display_line = DisplayLine(role=role, kind=kind, text=line)
            indent = self._indent_for_line(display_line)
            if role == "shell" and line[:2] in {"│ ", "└ "}:
                stdscr.addnstr(idx, indent, line[:2], 2, curses.color_pair(7))
                stdscr.addnstr(
                    idx,
                    indent + 2,
                    line[2:],
                    max(1, width - 1 - indent - 2),
                    self._color_for_line(display_line),
                )
            else:
                color = self._color_for_line(display_line)
                stdscr.addnstr(idx, indent, line, max(1, width - 1 - indent), color)

        stdscr.hline(height - 2, 0, ord("-"), max(1, width - 1))
        if self._prompt:
            prefix = f"{self._prompt_label}> "
            input_line = f"{prefix}{self._input_buffer}"
        else:
            input_line = "agent running; input locked"
        stdscr.addnstr(height - 1, 0, input_line, width - 1)
        stdscr.move(height - 1, min(display_width(input_line), max(0, width - 1)))
        stdscr.refresh()

    def _handle_key(self, key: object) -> None:
        if not self._prompt:
            return
        if key in ("\n", "\r", curses.KEY_ENTER):
            self._answers.put(self._input_buffer)
            self._prompt = ""
            self._prompt_label = ""
            self._input_buffer = ""
            return
        if key in ("\b", "\x7f", curses.KEY_BACKSPACE):
            self._input_buffer = self._input_buffer[:-1]
            return
        if isinstance(key, str) and key.isprintable():
            self._input_buffer += key

    def _append_message(self, role: str, payload: str) -> None:
        merged_shell = role == "shell" and self._should_merge_with_previous(role)
        if merged_shell:
            self._trim_trailing_spacer()
        title = self._title_for_role(role)
        if title and not merged_shell:
            self._lines.append(DisplayLine(role=role, text=title, kind="header"))
        lines = payload.splitlines() or [""]
        if role == "shell":
            for index, line in enumerate(lines):
                prefix = "└ " if index == len(lines) - 1 else "│ "
                self._lines.append(DisplayLine(role=role, text=f"{prefix}{line}", kind="shell"))
        else:
            for line in lines:
                self._lines.append(DisplayLine(role=role, text=line, kind="body"))
        self._lines.append(DisplayLine(role="spacer", text="", kind="spacer"))

    @staticmethod
    def _indent_for_line(line: DisplayLine) -> int:
        if line.kind == "header":
            return 0
        if line.role == "user":
            return 2
        if line.role == "assistant":
            return 4
        if line.role == "shell":
            return 6
        return 0

    @staticmethod
    def _color_for_line(line: DisplayLine) -> int:
        if line.kind == "header":
            mapping = {
                "user": curses.color_pair(2),
                "assistant": curses.color_pair(5) | curses.A_BOLD,
                "shell": curses.color_pair(5) | curses.A_BOLD,
                "status": curses.color_pair(4),
                "error": curses.color_pair(6),
            }
            return mapping.get(line.role, curses.A_NORMAL)
        if line.kind == "shell":
            return curses.color_pair(1)
        mapping = {
            "user": curses.color_pair(7),
            "assistant": curses.color_pair(7) | curses.A_DIM,
            "status": curses.color_pair(4),
            "error": curses.color_pair(6),
            "spacer": curses.A_NORMAL,
        }
        return mapping.get(line.role, curses.A_NORMAL)

    @staticmethod
    def _title_for_role(role: str) -> str:
        mapping = {
            "assistant": "Agent>",
            "shell": "Agent>",
            "user": "User>",
            "status": "Status",
            "error": "Error",
        }
        return mapping.get(role, "")

    def _should_merge_with_previous(self, role: str) -> bool:
        if role != "shell":
            return False
        for line in reversed(self._lines):
            if line.role == "spacer":
                continue
            return line.role in {"assistant", "shell"}
        return False

    def _trim_trailing_spacer(self) -> None:
        while self._lines and self._lines[-1].role == "spacer":
            self._lines.pop()

    def _activity_indicator(self) -> str:
        if self._activity == "idle":
            return ""
        frames = {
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
