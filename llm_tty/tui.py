from __future__ import annotations

import codecs
import json
import os
import select
import time
import sys
import termios
import tty
from pathlib import Path

from .tell_server import TellHub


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
        self._reply_rendered_lines = 0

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

        os.write(stdout_fd, stream_boundary("begin", self.session_id))
        self._reserve_status_line(stdout_fd)
        tty.setraw(stdin_fd)
        try:
            while self._running:
                self._poll_events(stdout_fd)
                self._poll_tell_requests()
                if self._prompt:
                    self._flush_pending_events(stdout_fd)
                    self._clear_status(stdout_fd)
                    self._read_reply(stdin_fd, stdout_fd, saved_mode)
                    tty.setraw(stdin_fd)
                    continue
                self._render_status(stdout_fd)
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
            self._clear_status(stdout_fd)
            self._restore_scroll_region(stdout_fd)
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)
            os.write(stdout_fd, stream_boundary("end", self.session_id))

    def _poll_events(self, stdout_fd: int) -> None:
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
            self._apply_event(stdout_fd, json.loads(raw_line.decode("utf-8")))

    def _poll_tell_requests(self) -> None:
        request = self._tell_hub.next_request()
        if request is None:
            return
        self._prompt = request.message

    def _flush_pending_events(self, stdout_fd: int, quiet_window: float = 0.05, timeout: float = 0.2) -> None:
        deadline = time.monotonic() + timeout
        last_change = time.monotonic()
        previous_offset = self._events_offset
        while time.monotonic() < deadline:
            self._poll_events(stdout_fd)
            if self._events_offset != previous_offset:
                previous_offset = self._events_offset
                last_change = time.monotonic()
                continue
            if time.monotonic() - last_change >= quiet_window:
                return
            time.sleep(0.01)

    def _apply_event(self, stdout_fd: int, event: dict[str, object]) -> None:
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
                self._clear_status(stdout_fd)
            return
        if event_type == "session.ended":
            self._llm_active = False
            self._clear_status(stdout_fd)
            self._running = False
            return
        if event_type == "runtime.error":
            self._llm_active = False
            self._clear_status(stdout_fd)
            return
        if event_type not in {"tty.input", "tty.output"}:
            return
        self._clear_status(stdout_fd)
        chunk = render_stream_event(event_type, data)
        if chunk:
            os.write(stdout_fd, chunk)

    def _read_reply(self, stdin_fd: int, stdout_fd: int, saved_mode: list[object]) -> None:
        reply = self._read_buffered_input(
            stdin_fd,
            stdout_fd,
            leading_newline=False,
            clear_on_submit=True,
        )
        self._tell_hub.submit_reply(reply)
        self._prompt = ""

    def _read_buffered_input(
        self,
        stdin_fd: int,
        stdout_fd: int,
        *,
        leading_newline: bool,
        clear_on_submit: bool,
    ) -> str:
        decoder = codecs.getincrementaldecoder("utf-8")()
        buffer = ""
        self._reply_rendered_lines = count_reply_lines(buffer)
        tty.setraw(stdin_fd)
        prefix = b"\n" if leading_newline else b""
        os.write(stdout_fd, prefix)
        self._render_reply_buffer(stdout_fd, buffer)
        try:
            while True:
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                if not data:
                    continue
                for byte in data:
                    if byte == 0x03:
                        raise KeyboardInterrupt
                    if byte == 0x0D:
                        if clear_on_submit:
                            self._clear_reply_buffer(stdout_fd)
                        else:
                            os.write(stdout_fd, b"\n")
                        return buffer
                    if byte == 0x0A:
                        buffer += "\n"
                        self._render_reply_buffer(stdout_fd, buffer)
                        continue
                    if byte in {0x08, 0x7F}:
                        if buffer:
                            buffer = buffer[:-1]
                            self._render_reply_buffer(stdout_fd, buffer)
                        continue
                    if byte < 0x20:
                        continue
                    chunk = decoder.decode(bytes([byte]), final=False)
                    if not chunk:
                        continue
                    buffer += chunk
                    self._render_reply_buffer(stdout_fd, buffer)
        finally:
            decoder.decode(b"", final=True)
            self._reply_rendered_lines = 0

    def _render_reply_buffer(self, stdout_fd: int, text: str) -> None:
        current_lines = count_reply_lines(text)
        payload = f"{rewind_reply_block(self._reply_rendered_lines)}{clear_reply_lines(self._reply_rendered_lines)}"
        if self._reply_rendered_lines > 1:
            payload += f"\x1b[{self._reply_rendered_lines - 1}A\r"
        payload += format_reply_buffer(text)
        self._reply_rendered_lines = current_lines
        os.write(stdout_fd, payload.encode("utf-8"))

    def _clear_reply_buffer(self, stdout_fd: int) -> None:
        payload = f"{rewind_reply_block(self._reply_rendered_lines)}{clear_reply_lines(self._reply_rendered_lines)}"
        if self._reply_rendered_lines > 1:
            payload += f"\x1b[{self._reply_rendered_lines - 1}A\r"
        self._reply_rendered_lines = 0
        os.write(stdout_fd, payload.encode("utf-8"))

    def _render_status(self, stdout_fd: int) -> None:
        if not self._llm_active:
            return
        frame = "|/-\\"[self._spinner_index % 4]
        self._spinner_index += 1
        self._write_status(stdout_fd, f"Thinking {frame}")

    def _clear_status(self, stdout_fd: int) -> None:
        self._write_status(stdout_fd, "")

    def _write_status(self, stdout_fd: int, text: str) -> None:
        try:
            lines = os.get_terminal_size(stdout_fd).lines
        except OSError:
            return
        if lines < 1:
            return
        payload = f"\x1b[s\x1b[{lines};1H\x1b[2K{text}\x1b[u"
        os.write(stdout_fd, payload.encode("utf-8"))

    def _reserve_status_line(self, stdout_fd: int) -> None:
        try:
            lines = os.get_terminal_size(stdout_fd).lines
        except OSError:
            return
        if lines < 2:
            return
        payload = f"\x1b[s\x1b[1;{lines - 1}r\x1b[{lines};1H\x1b[2K\x1b[u"
        os.write(stdout_fd, payload.encode("utf-8"))

    def _restore_scroll_region(self, stdout_fd: int) -> None:
        os.write(stdout_fd, b"\x1b[s\x1b[r\x1b[u")


def render_stream_event(event_type: str, data: dict[str, object]) -> bytes:
    text = str(data.get("raw_text") or data.get("text") or "")
    if not text:
        return b""
    if event_type == "tty.input":
        text = render_visible_input(text)
    return text.encode("utf-8")


def render_visible_input(text: str) -> str:
    visible = text
    visible = visible.replace("\x03", "^C")
    visible = visible.replace("\x04", "^D")
    visible = visible.replace("\x1a", "^Z")
    return visible


def format_reply_buffer(text: str) -> str:
    lines = text.split("\n")
    if not lines:
        return "> "
    return "\n".join(f"> {lines[0]}" if index == 0 else f"  {line}" for index, line in enumerate(lines))


def count_reply_lines(text: str) -> int:
    return len(text.split("\n"))


def clear_reply_lines(line_count: int) -> str:
    if line_count <= 0:
        return ""
    parts: list[str] = []
    for index in range(line_count):
        parts.append("\r\x1b[2K")
        if index < line_count - 1:
            parts.append("\n")
    parts.append("\x1b[1G")
    return "".join(parts)


def rewind_reply_block(line_count: int) -> str:
    if line_count <= 1:
        return "\r"
    return f"\r\x1b[{line_count - 1}A\r"


def stream_boundary(kind: str, session_id: str) -> bytes:
    label = "llm-tty begin" if kind == "begin" else "llm-tty end"
    prefix = "" if kind == "begin" else "\n"
    return f"{prefix}----- {label}: {session_id} -----\n".encode("utf-8")
