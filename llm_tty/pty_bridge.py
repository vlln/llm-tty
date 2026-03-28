from __future__ import annotations

import os
import pty
import select
import signal
from typing import Optional

from .frame import Frame, normalize_text


class PTYBridge:
    def __init__(
        self,
        bin_dir: str,
        idle_timeout_ms: int = 200,
        max_frame_ms: int = 5000,
        prompt: str = "",
    ) -> None:
        self.bin_dir = bin_dir
        self.idle_timeout_ms = idle_timeout_ms
        self.max_frame_ms = max_frame_ms
        self.prompt = prompt
        self.pid: Optional[int] = None
        self.master_fd: Optional[int] = None
        self.exit_status: Optional[int] = None

    def start(self) -> None:
        pid, master_fd = pty.fork()
        if pid == 0:
            env = os.environ.copy()
            env["PATH"] = f"{self.bin_dir}:{env.get('PATH', '')}"
            env["TERM"] = env.get("TERM", "xterm-256color")
            os.execvpe("bash", ["bash", "-i"], env)

        self.pid = pid
        self.master_fd = master_fd
        os.set_blocking(master_fd, False)

    def read_frame(self) -> Frame:
        if self.master_fd is None:
            raise RuntimeError("pty bridge not started")

        chunks: list[bytes] = []
        raw_len = 0
        deadline = self._now() + self.max_frame_ms / 1000
        reason = "idle"

        while True:
            if self._now() >= deadline:
                reason = "idle"
                break
            timeout = max(0.0, min(self.idle_timeout_ms / 1000, deadline - self._now()))
            readable, _, _ = select.select([self.master_fd], [], [], timeout)
            if readable:
                try:
                    chunk = os.read(self.master_fd, 4096)
                except OSError:
                    reason = "eof"
                    break
                if not chunk:
                    reason = "eof"
                    break
                chunks.append(chunk)
                raw_len += len(chunk)
                raw_text = b"".join(chunks).decode("utf-8", errors="replace")
                if self.prompt and raw_text.endswith(self.prompt):
                    reason = "prompt"
                    break
                if self._now() >= deadline:
                    reason = "idle"
                    break
                continue

            if chunks:
                reason = "idle"
                break

            if self._shell_exited():
                reason = "eof"
                break

        text = normalize_text(b"".join(chunks).decode("utf-8", errors="replace"), self.prompt)
        return Frame(text=text, reason=reason, raw_bytes=raw_len)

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
