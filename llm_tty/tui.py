from __future__ import annotations

import codecs
import json
import os
import re
import select
import sys
import termios
import time
import tty
from pathlib import Path

from .tell_server import TellHub


ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
ANSI_NON_SGR_CSI_RE = re.compile(r"\x1b\[(?![0-9;]*m)[0-?]*[ -/]*[@-~]")


class TUI:
    def __init__(self, session_id: str, events_path: Path, tell_hub: TellHub) -> None:
        self.session_id = session_id
        self.events_path = events_path
        self._tell_hub = tell_hub
        self._prompt = ""
        self._running = True
        self._events_offset = 0
        self._llm_active = False
        self._spinner_index = 0
        self._body_lines = append_visible_text([], stream_boundary("begin", self.session_id))
        self._input_buffer: str | None = None
        self._dirty = True

    def run(self) -> bool:
        try:
            self._run_stream_loop()
            return True
        except KeyboardInterrupt:
            return False

    def stop(self) -> None:
        self._running = False

    def _run_stream_loop(self) -> None:
        stdin_fd = sys.stdin.fileno()
        stdout_fd = sys.stdout.fileno()
        saved_mode = termios.tcgetattr(stdin_fd)

        tty.setraw(stdin_fd)
        try:
            while self._running:
                self._poll_events()
                self._poll_tell_requests()
                if self._prompt:
                    self._flush_pending_events()
                    self._read_reply(stdin_fd, stdout_fd)
                    tty.setraw(stdin_fd)
                    continue
                self._render_screen(stdout_fd)
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                if not data:
                    continue
                for byte in data:
                    if byte == 0x03:
                        raise KeyboardInterrupt
        finally:
            self._body_lines = append_visible_text(
                self._body_lines,
                stream_boundary("end", self.session_id),
            )
            self._dirty = True
            self._render_screen(stdout_fd, force=True, show_cursor=False)
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)
            os.write(stdout_fd, b"\x1b[?25h")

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

    def _poll_tell_requests(self) -> None:
        request = self._tell_hub.next_request()
        if request is None:
            return
        self._prompt = request.message

    def _flush_pending_events(self, quiet_window: float = 0.05, timeout: float = 0.2) -> None:
        deadline = time.monotonic() + timeout
        last_change = time.monotonic()
        previous_offset = self._events_offset
        while time.monotonic() < deadline:
            self._poll_events()
            if self._events_offset != previous_offset:
                previous_offset = self._events_offset
                last_change = time.monotonic()
                continue
            if time.monotonic() - last_change >= quiet_window:
                return
            time.sleep(0.01)

    def _apply_event(self, event: dict[str, object]) -> None:
        event_type = str(event["type"])
        data = event.get("data", {})
        if not isinstance(data, dict):
            return
        if event_type == "context.message":
            role = str(data.get("role", ""))
            if role == "user":
                self._llm_active = True
            elif role == "assistant":
                self._llm_active = False
            self._dirty = True
            return
        if event_type == "session.ended":
            self._llm_active = False
            self._running = False
            self._dirty = True
            return
        if event_type == "runtime.error":
            self._llm_active = False
            self._dirty = True
            return
        if event_type not in {"tty.input", "tty.output"}:
            return
        chunk = render_stream_text(event_type, data)
        if chunk:
            self._body_lines = append_visible_text(self._body_lines, chunk)
            self._dirty = True

    def _read_reply(self, stdin_fd: int, stdout_fd: int) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")()
        buffer = ""
        self._input_buffer = buffer
        self._dirty = True
        self._render_screen(stdout_fd, force=True)
        try:
            while True:
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    self._render_screen(stdout_fd)
                    continue
                data = os.read(stdin_fd, 64)
                if not data:
                    continue
                for byte in data:
                    if byte == 0x03:
                        raise KeyboardInterrupt
                    if byte == 0x0D:
                        self._input_buffer = None
                        self._dirty = True
                        self._render_screen(stdout_fd, force=True, show_cursor=False)
                        self._tell_hub.submit_reply(buffer)
                        self._prompt = ""
                        return
                    if byte == 0x0A:
                        buffer += "\n"
                        self._input_buffer = buffer
                        self._dirty = True
                        self._render_screen(stdout_fd, force=True)
                        continue
                    if byte in {0x08, 0x7F}:
                        if buffer:
                            buffer = buffer[:-1]
                            self._input_buffer = buffer
                            self._dirty = True
                            self._render_screen(stdout_fd, force=True)
                        continue
                    if byte < 0x20:
                        continue
                    chunk = decoder.decode(bytes([byte]), final=False)
                    if not chunk:
                        continue
                    buffer += chunk
                    self._input_buffer = buffer
                    self._dirty = True
                    self._render_screen(stdout_fd, force=True)
        finally:
            decoder.decode(b"", final=True)
            self._input_buffer = None
            self._dirty = True

    def _render_screen(self, stdout_fd: int, force: bool = False, show_cursor: bool = True) -> None:
        if not force and not self._dirty and not self._llm_active:
            return
        try:
            size = os.get_terminal_size(stdout_fd)
        except OSError:
            return
        rows = max(1, size.lines)
        cols = max(1, size.columns)
        overlay_lines: list[str] = []
        input_lines = format_reply_buffer(self._input_buffer).split("\n") if self._input_buffer is not None else []
        if self._llm_active and self._input_buffer is None:
            frame = "|/-\\"[self._spinner_index % 4]
            self._spinner_index += 1
            overlay_lines.append(f"Thinking {frame}")

        body_height = max(0, rows - len(overlay_lines) - len(input_lines))
        visible_body = self._body_lines[-body_height:] if body_height else []
        screen_lines = visible_body + input_lines
        if len(screen_lines) < rows - len(overlay_lines):
            screen_lines.extend([""] * ((rows - len(overlay_lines)) - len(screen_lines)))
        screen_lines.extend(overlay_lines)
        if len(screen_lines) < rows:
            screen_lines.extend([""] * (rows - len(screen_lines)))

        payload = build_screen_payload(
            screen_lines,
            rows,
            cols,
            input_buffer=self._input_buffer,
            input_start_row=max(1, len(visible_body) + 1) if input_lines else None,
            show_cursor=show_cursor,
        )
        os.write(stdout_fd, payload.encode("utf-8"))
        self._dirty = False


def render_stream_text(event_type: str, data: dict[str, object]) -> str:
    if event_type == "tty.output":
        text = sanitize_output_for_display(str(data.get("raw_text") or data.get("text") or ""))
    else:
        text = str(data.get("raw_text") or data.get("text") or "")
    if not text:
        return ""
    if event_type == "tty.input":
        return render_visible_input(text)
    return text


def render_visible_input(text: str) -> str:
    visible = text
    visible = visible.replace("\x03", "^C")
    visible = visible.replace("\x04", "^D")
    visible = visible.replace("\x1a", "^Z")
    return visible


def sanitize_output_for_display(text: str) -> str:
    text = text.replace("\r\r\n", "\n").replace("\r\n", "\n")
    text = ANSI_OSC_RE.sub("", text)
    return ANSI_NON_SGR_CSI_RE.sub("", text)


def format_reply_buffer(text: str) -> str:
    lines = text.split("\n")
    if not lines:
        return "> "
    return "\n".join(f"> {lines[0]}" if index == 0 else f"  {line}" for index, line in enumerate(lines))


def append_visible_text(lines: list[str], text: str) -> list[str]:
    current = list(lines) if lines else [""]
    for char in text:
        if char == "\n":
            current.append("")
        elif char == "\r":
            current[-1] = ""
        else:
            current[-1] += char
    return current


def truncate_for_display(text: str, width: int) -> str:
    if width <= 0:
        return ""
    return text[:width]


def build_screen_payload(
    screen_lines: list[str],
    rows: int,
    cols: int,
    *,
    input_buffer: str | None,
    input_start_row: int | None,
    show_cursor: bool,
) -> str:
    payload = ["\x1b[?25l"]
    for index, line in enumerate(screen_lines[:rows], start=1):
        payload.append(f"\x1b[{index};1H")
        payload.append(truncate_for_display(line, cols))
        payload.append("\x1b[K")

    if show_cursor and input_buffer is not None:
        input_lines = format_reply_buffer(input_buffer).split("\n")
        cursor_row = min(rows, (input_start_row or rows) + len(input_lines) - 1)
        cursor_col = min(cols, len(input_lines[-1]) + 1)
        payload.append(f"\x1b[{cursor_row};{cursor_col}H\x1b[?25h")
    elif show_cursor:
        payload.append("\x1b[?25h")
    return "".join(payload)


def stream_boundary(kind: str, session_id: str) -> str:
    label = "llm-tty begin" if kind == "begin" else "llm-tty end"
    prefix = "" if kind == "begin" else "\n"
    return f"{prefix}----- {label}: {session_id} -----\n"
