from __future__ import annotations

import codecs
import json
import os
import select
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
        self._input_buffer = ""
        self._running = True
        self._events_offset = 0
        self._decoder = codecs.getincrementaldecoder("utf-8")()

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
        tty.setraw(stdin_fd)
        try:
            while self._running:
                self._poll_events(stdout_fd)
                self._poll_tell_requests()
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                if not data:
                    continue
                for byte in data:
                    self._handle_byte(stdout_fd, byte)
        finally:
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
        self._input_buffer = ""
        self._decoder = codecs.getincrementaldecoder("utf-8")()

    def _apply_event(self, stdout_fd: int, event: dict[str, object]) -> None:
        event_type = str(event["type"])
        data = event.get("data", {})
        if not isinstance(data, dict):
            return
        if event_type == "session.ended":
            self._running = False
            return
        if event_type not in {"tty.input", "tty.output"}:
            return
        chunk = render_stream_event(event_type, data)
        if chunk:
            os.write(stdout_fd, chunk)

    def _handle_byte(self, stdout_fd: int, byte: int) -> None:
        if byte == 0x03 and not self._prompt:
            raise KeyboardInterrupt
        if byte == 0x03 and self._prompt:
            os.write(stdout_fd, b"\r\x1b[2K^C\r\n")
            self._tell_hub.cancel_current()
            self._prompt = ""
            self._input_buffer = ""
            self._decoder = codecs.getincrementaldecoder("utf-8")()
            return
        if not self._prompt:
            return
        if byte in {0x0D, 0x0A}:
            os.write(stdout_fd, b"\r\x1b[2K")
            self._tell_hub.submit_reply(self._input_buffer)
            self._prompt = ""
            self._input_buffer = ""
            self._decoder = codecs.getincrementaldecoder("utf-8")()
            return
        if byte in {0x08, 0x7F}:
            if self._input_buffer:
                self._input_buffer = self._input_buffer[:-1]
                self._decoder = codecs.getincrementaldecoder("utf-8")()
                self._redraw_input(stdout_fd)
            return
        if byte in {0x04, 0x1A}:
            return
        if 32 <= byte <= 126 or byte >= 128:
            char = self._decoder.decode(bytes([byte]), final=False)
            if not char:
                return
            self._input_buffer += char
            self._redraw_input(stdout_fd)

    def _redraw_input(self, stdout_fd: int) -> None:
        os.write(stdout_fd, b"\r\x1b[2K")
        if self._input_buffer:
            os.write(stdout_fd, self._input_buffer.encode("utf-8"))


def render_stream_event(event_type: str, data: dict[str, object]) -> bytes:
    text = str(data.get("raw_text") or data.get("text") or "")
    if not text:
        return b""
    if event_type == "tty.input":
        text = f"{render_visible_input(text)}\r\n"
    return text.encode("utf-8")


def render_visible_input(text: str) -> str:
    visible = text
    visible = visible.replace("\x03", "^C")
    visible = visible.replace("\x04", "^D")
    visible = visible.replace("\x1a", "^Z")
    return visible


def stream_boundary(kind: str, session_id: str) -> bytes:
    label = "llm-tty begin" if kind == "begin" else "llm-tty end"
    return f"\n----- {label}: {session_id} -----\n".encode("utf-8")
