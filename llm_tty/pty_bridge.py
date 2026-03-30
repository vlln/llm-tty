from __future__ import annotations

import os
import pty
import re
import select
import signal
import sys
import termios
import time
from dataclasses import dataclass
from typing import Callable

ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
SUBMIT_ECHO_PREFIX_RE = re.compile(br"^(?:\x1b\[\?2004l)?\r(?:\r\n|\n)")


@dataclass
class Frame:
    text: str
    reason: str
    boundary: str = ""


class PTYBridge:
    def __init__(
        self,
        command: list[str],
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        event_writer: Callable[[str, dict[str, object]], None] | None = None,
        idle_timeout_ms: int = 200,
        max_frame_ms: int = 5000,
    ) -> None:
        self.command = command
        self.env = env or {}
        self.cwd = cwd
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
            attrs[3] &= ~termios.ECHO  # 从 Slave 层面关闭本机回显，减少噪声
            termios.tcsetattr(0, termios.TCSANOW, attrs)
            if self.cwd:
                os.chdir(self.cwd)
            child_env = os.environ.copy()
            child_env.update(self.env)
            child_env["TERM"] = child_env.get("TERM", "xterm-256color")
            os.execvpe(self.command[0], self.command, child_env)
        
        self.pid = pid
        self.master_fd = master_fd
        os.set_blocking(master_fd, False)

    def read_frame(self, boundary_checker: Callable[[str], str] | None = None) -> Frame:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")

        buffer = bytearray()
        deadline = time.monotonic() + self.max_frame_ms / 1000
        is_first_chunk = True

        while True:
            now = time.monotonic()
            if now >= deadline:
                return Frame(text=self._normalize(buffer), reason="idle")

            timeout = min(self.idle_timeout_ms / 1000, deadline - now)
            readable, _, _ = select.select([self.master_fd], [], [], max(0.0, timeout))

            if readable:
                try:
                    chunk = os.read(self.master_fd, 4096)
                except OSError:
                    return Frame(text=self._normalize(buffer), reason="eof")

                if not chunk:
                    return Frame(text=self._normalize(buffer), reason="eof")

                # 只在发送命令后的第一个数据包去剔除命令本身的Echo回显
                if is_first_chunk and self._pending_submit_echo:
                    self._pending_submit_echo = False
                    chunk = SUBMIT_ECHO_PREFIX_RE.sub(b"", chunk, count=1)

                is_first_chunk = False

                if not chunk:
                    continue

                self._record_event("tty.output", chunk)
                buffer.extend(chunk)

                # 全量 Buffer 归一化：防御由于 IO 截断导致的 ANSI 字符半切割漏网问题
                text = self._normalize(buffer)
                boundary = boundary_checker(text) if boundary_checker is not None else ""
                if boundary:
                    return Frame(text=text, reason="boundary", boundary=boundary)
                continue

            if buffer:
                return Frame(text=self._normalize(buffer), reason="idle")
            
            if self._process_exited():
                return Frame(text=self._normalize(buffer), reason="eof")

    def handoff_stdio_until_boundary(self, boundary_checker: Callable[[str], str]) -> Frame:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")

        stdin_fd = sys.stdin.fileno()
        stdout_fd = sys.stdout.fileno()
        saved_mode = termios.tcgetattr(stdin_fd)
        buffer = bytearray()

        tty_mode = termios.tcgetattr(stdin_fd)
        tty_mode[3] &= ~(termios.ICANON | termios.ECHO)
        tty_mode[6][termios.VMIN] = 1
        tty_mode[6][termios.VTIME] = 0
        termios.tcsetattr(stdin_fd, termios.TCSADRAIN, tty_mode)

        try:
            while True:
                readable, _, _ = select.select([stdin_fd, self.master_fd], [], [])
                if self.master_fd in readable:
                    try:
                        chunk = os.read(self.master_fd, 4096)
                    except OSError:
                        return Frame(text=self._normalize(buffer), reason="eof")

                    if not chunk:
                        return Frame(text=self._normalize(buffer), reason="eof")

                    os.write(stdout_fd, chunk)
                    buffer.extend(chunk)
                    text = self._normalize(buffer)
                    boundary = boundary_checker(text)
                    if boundary:
                        return Frame(text=text, reason="boundary", boundary=boundary)

                if stdin_fd in readable:
                    data = os.read(stdin_fd, 64)
                    if not data:
                        continue
                    os.write(self.master_fd, data)
        finally:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)

    def send_text(self, text: str) -> None:
        payload = (text if text.endswith("\n") else f"{text}\n").encode("utf-8")
        self._send(payload, submit=True)

    def send_bytes(self, data: bytes) -> None:
        self._send(data, submit=False)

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

    def set_event_writer(self, event_writer: Callable[[str, dict[str, object]], None] | None) -> None:
        self.event_writer = event_writer

    def _process_exited(self) -> bool:
        if self.pid is None:
            return True
        result, status = os.waitpid(self.pid, os.WNOHANG)
        if result != self.pid:
            return False
        self.exit_status = self._decode_status(status)
        return True

    def _normalize(self, buffer: bytearray) -> str:
        text = buffer.decode("utf-8", errors="replace")
        text = text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
        text = ANSI_OSC_RE.sub("", text)
        return ANSI_CSI_RE.sub("", text)

    def _send(self, data: bytes, submit: bool) -> None:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")
        if not data:
            return
        
        self._pending_submit_echo = submit
        
        # 将发向 master 的字符转化为人类终端直观换行格式用于显示
        display_text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        self._record_event("tty.input", data, display_chunk=display_text.encode("utf-8"))
        
        os.write(self.master_fd, data)

    def _record_event(self, event_type: str, chunk: bytes, display_chunk: bytes | None = None) -> None:
        if self.event_writer is None or not chunk:
            return
        raw_text = (display_chunk if display_chunk is not None else chunk).decode("utf-8", errors="replace")
        self.event_writer(event_type, {"raw_text": raw_text})

    @staticmethod
    def _decode_status(status: int) -> int:
        if os.WIFEXITED(status):
            return os.WEXITSTATUS(status)
        if os.WIFSIGNALED(status):
            return 128 + os.WTERMSIG(status)
        return 1
