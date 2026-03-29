from __future__ import annotations

from dataclasses import dataclass
import os
import pty
import re
import select
import signal
import termios
import time
from typing import Callable


ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
SUBMIT_ECHO_PREFIX_RE = re.compile(br"^(?:\x1b\[\?2004l)?\r(?:\r\n|\n)")


@dataclass
class Frame:
    raw_text: str
    text: str
    reason: str


class PTYBridge:
    def __init__(
        self,
        command: list[str],
        env: dict[str, str] | None = None,
        event_writer: Callable[[str, dict[str, object]], None] | None = None,
        idle_timeout_ms: int = 200,
        max_frame_ms: int = 5000,
    ) -> None:
        self.command = command
        self.env = env or {}
        self.event_writer = event_writer
        self.idle_timeout_ms = idle_timeout_ms
        self.max_frame_ms = max_frame_ms
        self.pid: int | None = None
        self.master_fd: int | None = None
        self.exit_status: int | None = None
        self._pending_submit_echo = False

    def start(self) -> None:
        pid, master_fd = pty.fork()
        if pid == 0:
            attrs = termios.tcgetattr(0)
            attrs[3] &= ~termios.ECHO
            termios.tcsetattr(0, termios.TCSANOW, attrs)
            child_env = os.environ.copy()
            child_env.update(self.env)
            child_env["TERM"] = child_env.get("TERM", "xterm-256color")
            os.execvpe(self.command[0], self.command, child_env)
        self.pid = pid
        self.master_fd = master_fd
        os.set_blocking(master_fd, False)

    def read_frame(self) -> Frame:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")

        chunks: list[bytes] = []
        text_chunks: list[str] = []
        deadline = time.monotonic() + self.max_frame_ms / 1000

        while True:
            if time.monotonic() >= deadline:
                raw_text = self._decode_raw(chunks)
                return Frame(raw_text=raw_text, text="".join(text_chunks), reason="idle")
            timeout = min(self.idle_timeout_ms / 1000, deadline - time.monotonic())
            readable, _, _ = select.select([self.master_fd], [], [], max(0.0, timeout))
            if readable:
                try:
                    chunk = os.read(self.master_fd, 4096)
                except OSError:
                    raw_text = self._decode_raw(chunks)
                    return Frame(raw_text=raw_text, text="".join(text_chunks), reason="eof")
                if not chunk:
                    raw_text = self._decode_raw(chunks)
                    return Frame(raw_text=raw_text, text="".join(text_chunks), reason="eof")
                chunk = self._strip_submit_echo(chunk)
                if not chunk:
                    continue
                normalized = self._normalize(chunk.decode("utf-8", errors="replace"))
                self._record_event("tty.output", chunk, normalized_text=normalized)
                chunks.append(chunk)
                text_chunks.append(normalized)
                continue
            if chunks:
                raw_text = self._decode_raw(chunks)
                return Frame(raw_text=raw_text, text="".join(text_chunks), reason="idle")
            if self._process_exited():
                raw_text = self._decode_raw(chunks)
                return Frame(raw_text=raw_text, text="".join(text_chunks), reason="eof")

    def send_text(self, text: str) -> None:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")
        payload = (text if text.endswith("\n") else f"{text}\n").encode("utf-8")
        self._pending_submit_echo = payload.endswith(b"\n")
        self._record_event("tty.input", payload, display_chunk=self._display_input(payload))
        os.write(self.master_fd, payload)

    def send_bytes(self, data: bytes) -> None:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")
        if data:
            self._pending_submit_echo = False
            self._record_event("tty.input", data, display_chunk=self._display_input(data))
            os.write(self.master_fd, data)

    def wait(self) -> int:
        if self.exit_status is not None:
            return self.exit_status
        if self.pid is None:
            return 0
        _, status = os.waitpid(self.pid, 0)
        self.exit_status = self._decode_status(status)
        return self.exit_status

    def terminate(self) -> None:
        if self.pid is None:
            return
        try:
            os.kill(self.pid, signal.SIGHUP)
        except ProcessLookupError:
            pass

    def close(self) -> None:
        if self.master_fd is None:
            return
        try:
            os.close(self.master_fd)
        except OSError:
            pass
        self.master_fd = None

    def _process_exited(self) -> bool:
        if self.pid is None:
            return True
        result, status = os.waitpid(self.pid, os.WNOHANG)
        if result != self.pid:
            return False
        self.exit_status = self._decode_status(status)
        return True

    def _decode_raw(self, chunks: list[bytes]) -> str:
        return b"".join(chunks).decode("utf-8", errors="replace")

    def _normalize(self, text: str) -> str:
        text = text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
        text = ANSI_OSC_RE.sub("", text)
        return ANSI_CSI_RE.sub("", text)

    def _display_input(self, chunk: bytes) -> bytes:
        text = chunk.decode("utf-8", errors="replace")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = text.replace("\n", "\r\n")
        return text.encode("utf-8")

    def _strip_submit_echo(self, chunk: bytes) -> bytes:
        if not self._pending_submit_echo:
            return chunk
        self._pending_submit_echo = False
        return SUBMIT_ECHO_PREFIX_RE.sub(b"", chunk, count=1)

    def _record_event(
        self,
        event_type: str,
        chunk: bytes,
        display_chunk: bytes | None = None,
        normalized_text: str | None = None,
    ) -> None:
        if self.event_writer is None:
            return
        if not chunk:
            return
        raw_text = self._decode_raw([display_chunk if display_chunk is not None else chunk])
        self.event_writer(
            event_type,
            {"text": normalized_text if normalized_text is not None else self._normalize(raw_text), "raw_text": raw_text},
        )

    @staticmethod
    def _decode_status(status: int) -> int:
        if os.WIFEXITED(status):
            return os.WEXITSTATUS(status)
        if os.WIFSIGNALED(status):
            return 128 + os.WTERMSIG(status)
        return 1
