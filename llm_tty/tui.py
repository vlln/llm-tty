from __future__ import annotations

import codecs
import os
import select
import sys
import termios
import tty
from queue import Empty, Queue

from .tell_server import TellHub, TellRequest


class TUI:
    def __init__(self, session_id: str, event_queue: Queue[dict[str, object]], tell_hub: TellHub) -> None:
        self.session_id = session_id
        self.event_queue = event_queue
        self._tell_hub = tell_hub
        self._request: TellRequest | None = None
        self._running = True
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
        tty.setraw(stdin_fd)
        try:
            while self._running:
                self._poll_events(stdout_fd)
                if self._request is None:
                    self._request = self._tell_hub.next_request()
                
                if self._request is not None:
                    self._poll_events(stdout_fd)
                    self._read_reply(stdin_fd, stdout_fd)
                    tty.setraw(stdin_fd)
                    continue
                
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                if b"\x03" in data:
                    raise KeyboardInterrupt
        finally:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)
            os.write(stdout_fd, stream_boundary("end", self.session_id))

    def _poll_events(self, stdout_fd: int) -> None:
        while True:
            try:
                event = self.event_queue.get_nowait()
                self._apply_event(stdout_fd, event)
            except Empty:
                break

    def _apply_event(self, stdout_fd: int, event: dict[str, object]) -> None:
        event_type = str(event.get("type", ""))
        data = event.get("data", {})
        if not isinstance(data, dict):
            return
        if event_type == "session.ended":
            self._running = False
            return
        if event_type in {"tty.input", "tty.output"}:
            text = str(data.get("raw_text") or "")
            if not text:
                return
            if event_type == "tty.input":
                text = text.replace("\x03", "^C").replace("\x04", "^D").replace("\x1a", "^Z")
            os.write(stdout_fd, text.encode("utf-8"))

    def _read_reply(self, stdin_fd: int, stdout_fd: int) -> None:
        if self._request is None:
            return
        decoder = codecs.getincrementaldecoder("utf-8")()
        buffer = ""
        self._reply_rendered_lines = 0
        self._render_reply_buffer(stdout_fd, buffer)
        try:
            while self._running:
                readable, _, _ = select.select([stdin_fd], [], [], 0.05)
                if not readable:
                    continue
                data = os.read(stdin_fd, 64)
                for byte in data:
                    if byte == 0x03:
                        self._clear_reply_buffer(stdout_fd)
                        self._tell_hub.submit_reply(self._request, "")
                        self._request = None
                        raise KeyboardInterrupt
                    if byte == 0x0D:
                        self._clear_reply_buffer(stdout_fd)
                        self._tell_hub.submit_reply(self._request, buffer)
                        self._request = None
                        return
                    if byte == 0x0A:
                        buffer += "\n"
                        self._render_reply_buffer(stdout_fd, buffer)
                    elif byte in {0x08, 0x7F}:
                        if buffer:
                            buffer = buffer[:-1]
                            self._render_reply_buffer(stdout_fd, buffer)
                    elif byte >= 0x20:
                        chunk = decoder.decode(bytes([byte]), final=False)
                        if chunk:
                            buffer += chunk
                            self._render_reply_buffer(stdout_fd, buffer)
        finally:
            decoder.decode(b"", final=True)

    def _render_reply_buffer(self, stdout_fd: int, text: str) -> None:
        lines = text.split("\n")
        current_lines = len(lines)
        reset = reset_reply_block(self._reply_rendered_lines)
        formatted = "\n".join(f"> {lines[0]}" if i == 0 else f"  {line}" for i, line in enumerate(lines))
        os.write(stdout_fd, f"{reset}{formatted}".encode("utf-8"))
        self._reply_rendered_lines = current_lines

    def _clear_reply_buffer(self, stdout_fd: int) -> None:
        payload = reset_reply_block(self._reply_rendered_lines)
        self._reply_rendered_lines = 0
        os.write(stdout_fd, payload.encode("utf-8"))


def reset_reply_block(line_count: int) -> str:
    if line_count <= 0:
        return ""
    parts: list[str] = []
    for index in range(line_count):
        parts.append("\r\x1b[2K")
        if index < line_count - 1:
            parts.append("\n")
    parts.append("\x1b[1G")
    if line_count > 1:
        parts.append(f"\x1b[{line_count - 1}A\r")
    return "".join(parts)


def stream_boundary(kind: str, session_id: str) -> bytes:
    label = "llm-tty begin" if kind == "begin" else "llm-tty end"
    prefix = "" if kind == "begin" else "\n"
    return f"{prefix}----- {label}: {session_id} -----\n".encode("utf-8")
