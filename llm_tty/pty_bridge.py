from __future__ import annotations

import os
import pty
import select
import signal
from typing import Optional

from .frame import ControlEvent, Frame, normalize_text
from .shell_runtime import build_shell_runtime_rcfile


class PTYBridge:
    def __init__(
        self,
        idle_timeout_ms: int = 200,
        max_frame_ms: int = 5000,
    ) -> None:
        self.idle_timeout_ms = idle_timeout_ms
        self.max_frame_ms = max_frame_ms
        self.pid: Optional[int] = None
        self.master_fd: Optional[int] = None
        self.exit_status: Optional[int] = None
        self.control_fd: Optional[int] = None
        self._control_buffer = ""
        self._runtime_rcfile: Optional[str] = None

    def start(self) -> None:
        control_read_fd, control_write_fd = os.pipe()
        os.set_inheritable(control_write_fd, True)
        self._runtime_rcfile = build_shell_runtime_rcfile(control_write_fd)
        pid, master_fd = pty.fork()
        if pid == 0:
            os.close(control_read_fd)
            env = os.environ.copy()
            env["TERM"] = env.get("TERM", "xterm-256color")
            os.execvpe("bash", ["bash", "--rcfile", self._runtime_rcfile, "-i"], env)

        os.close(control_write_fd)
        self.pid = pid
        self.master_fd = master_fd
        self.control_fd = control_read_fd
        os.set_blocking(master_fd, False)
        os.set_blocking(control_read_fd, False)

    def read_frame(self) -> Frame:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")
        if self.control_fd is None:
            raise RuntimeError("control bridge not started")

        chunks: list[bytes] = []
        control_events: list[ControlEvent] = []
        deadline = self._now() + self.max_frame_ms / 1000
        reason = "idle"

        while True:
            if self._now() >= deadline:
                reason = "idle"
                break
            timeout = max(0.0, min(self.idle_timeout_ms / 1000, deadline - self._now()))
            readable, _, _ = select.select([self.master_fd, self.control_fd], [], [], timeout)
            if readable:
                if self.control_fd in readable:
                    try:
                        chunk = os.read(self.control_fd, 4096)
                    except OSError:
                        chunk = b""
                    if chunk:
                        control_events.extend(self._decode_control_events(chunk))
                if self.master_fd in readable:
                    try:
                        chunk = os.read(self.master_fd, 4096)
                    except OSError:
                        reason = "eof"
                        break
                    if not chunk:
                        reason = "eof"
                        break
                    chunks.append(chunk)
                if self._now() >= deadline:
                    reason = "idle"
                    break
                continue

            if chunks:
                reason = "idle"
                break
            if control_events:
                continue

            if self._shell_exited():
                reason = "eof"
                break

        text = normalize_text(b"".join(chunks).decode("utf-8", errors="replace"))
        return Frame(text=text, reason=reason, control_events=control_events)

    def send_text(self, text: str) -> None:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")
        payload = text if text.endswith("\n") else f"{text}\n"
        os.write(self.master_fd, payload.encode("utf-8"))

    def wait(self) -> int:
        if self.exit_status is not None:
            return self.exit_status
        if self.pid is None:
            return 0
        _, status = os.waitpid(self.pid, 0)
        self.exit_status = self._decode_status(status)
        return self.exit_status

    def terminate(self) -> None:
        if self.pid is not None:
            try:
                os.kill(self.pid, signal.SIGHUP)
            except ProcessLookupError:
                pass

    def close(self) -> None:
        if self.master_fd is not None:
            try:
                os.close(self.master_fd)
            except OSError:
                pass
            self.master_fd = None
        if self.control_fd is not None:
            try:
                os.close(self.control_fd)
            except OSError:
                pass
            self.control_fd = None
        if self._runtime_rcfile is not None:
            try:
                os.unlink(self._runtime_rcfile)
            except FileNotFoundError:
                pass
            self._runtime_rcfile = None

    def _shell_exited(self) -> bool:
        if self.pid is None:
            return True
        result, status = os.waitpid(self.pid, os.WNOHANG)
        if result == self.pid:
            self.exit_status = self._decode_status(status)
            return True
        return False

    @staticmethod
    def _now() -> float:
        import time

        return time.monotonic()

    @staticmethod
    def _decode_status(status: int) -> int:
        if os.WIFEXITED(status):
            return os.WEXITSTATUS(status)
        if os.WIFSIGNALED(status):
            return 128 + os.WTERMSIG(status)
        return 1

    def _decode_control_events(self, chunk: bytes) -> list[ControlEvent]:
        self._control_buffer += chunk.decode("utf-8", errors="replace")
        lines = self._control_buffer.splitlines(keepends=True)
        events: list[ControlEvent] = []

        if lines and not lines[-1].endswith("\n"):
            self._control_buffer = lines.pop()
        else:
            self._control_buffer = ""

        for line in lines:
            raw = line.rstrip("\r\n")
            if raw.startswith("TELL\t"):
                events.append(ControlEvent(kind="tell", message=raw[5:]))
        return events
