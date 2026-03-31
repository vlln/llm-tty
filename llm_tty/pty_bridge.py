from __future__ import annotations

import os
import pty
import re
import select
import signal
import socket
import sys
import termios
import time
from dataclasses import dataclass
from typing import Callable

ANSI_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
ANSI_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")
SUBMIT_ECHO_PREFIX_RE = re.compile(br"^(?:\x1b\[\?2004l\r?)*(?:\r\n|\n)")


@dataclass
class Frame:
    text: str
    reason: str
    boundary: str = ""
    raw_text: str = ""


class PTYBridge:
    def __init__(
        self,
        command: list[str],
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        event_writer: Callable[[str, dict[str, object]], None] | None = None,
        idle_timeout_ms: int = 200,
        max_frame_ms: int = 5000,
        control_socket_path: str | None = None,
    ) -> None:
        self.command = command
        self.env = env or {}
        self.cwd = cwd
        self.event_writer = event_writer
        self.idle_timeout_ms = idle_timeout_ms
        self.max_frame_ms = max_frame_ms
        self.control_socket_path = control_socket_path
        self.pid: int | None = None
        self.master_fd: int | None = None
        self.exit_status: int | None = None
        self._pending_submit_echo = False
        self._pending_submit_echo_bytes = b""
        self._control_server: socket.socket | None = None
        self._control_clients: dict[socket.socket, bytearray] = {}
        self._pause_count = 0
        self._shutdown_requested = False

    def start(self) -> None:
        pid, master_fd = pty.fork()
        if pid == 0:
            if self.cwd: os.chdir(self.cwd)
            child_env = {**os.environ, **self.env}
            child_env.setdefault("TERM", "xterm-256color")
            os.execvpe(self.command[0], self.command, child_env)
        
        self.pid = pid
        self.master_fd = master_fd
        os.set_blocking(master_fd, False)
        self._start_control_server()

    def read_frame(self, boundary_checker: Callable[[str], str] | None = None) -> Frame:
        buffer = bytearray()
        deadline = time.monotonic() + self.max_frame_ms / 1000
        paused_since: float | None = None

        while True:
            now = time.monotonic()
            if self._shutdown_requested: return self._frame_from_buffer(buffer, reason="eof")
            if self._pause_count == 0 and now >= deadline: return self._frame_from_buffer(buffer, reason="idle")

            timeout = self.idle_timeout_ms / 1000
            if self._pause_count == 0: timeout = min(timeout, deadline - now)
            
            readable, _, _ = select.select([h for h in (self.master_fd, self._control_server, *self._control_clients) if h is not None], [], [], max(0.0, timeout))

            if self._control_server in readable:
                self._accept_control_client()
                
            if self._control_clients:
                control_state = self._consume_control_commands(readable)
                if control_state == "paused" and paused_since is None: paused_since = time.monotonic()
                elif control_state == "resumed" and paused_since is not None:
                    deadline += time.monotonic() - paused_since
                    paused_since = None
                if self._shutdown_requested: return self._frame_from_buffer(buffer, reason="eof")

            if self.master_fd in readable:
                if not (chunk := self._read_master_chunk()): return self._frame_from_buffer(buffer, reason="eof")
                if self._pending_submit_echo: chunk = self._strip_submit_echo(chunk)
                self._record_event("tty.output", chunk)
                buffer.extend(chunk)

                if boundary_checker and (boundary := boundary_checker(self._normalize(buffer))):
                    return self._frame_from_buffer(buffer, reason="boundary", boundary=boundary)
                continue

            if buffer and self._pause_count == 0: return self._frame_from_buffer(buffer, reason="idle")
            if self._process_exited(): return self._frame_from_buffer(buffer, reason="eof")

    def handoff_stdio_until_boundary(self, boundary_checker: Callable[[str], str]) -> Frame:
        stdin_fd, stdout_fd = sys.stdin.fileno(), sys.stdout.fileno()
        saved_mode = termios.tcgetattr(stdin_fd)
        buffer = bytearray()

        tty_mode = termios.tcgetattr(stdin_fd)
        tty_mode[3] &= ~(termios.ICANON | termios.ECHO)
        tty_mode[6][termios.VMIN], tty_mode[6][termios.VTIME] = 1, 0
        termios.tcsetattr(stdin_fd, termios.TCSADRAIN, tty_mode)

        try:
            while True:
                readable, _, _ = select.select([stdin_fd, self.master_fd], [], [])
                if self.master_fd in readable:
                    if not (chunk := self._read_master_chunk()): return self._frame_from_buffer(buffer, reason="eof")
                    os.write(stdout_fd, chunk)
                    buffer.extend(chunk)
                    if boundary := boundary_checker(self._normalize(buffer)):
                        return self._frame_from_buffer(buffer, reason="boundary", boundary=boundary)

                if stdin_fd in readable and (data := os.read(stdin_fd, 64)):
                    os.write(self.master_fd, data)
        finally:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, saved_mode)

    def send_text(self, text: str) -> None:
        self._send((text if text.endswith("\n") else f"{text}\n").encode("utf-8"), submit=True)

    def send_bytes(self, data: bytes) -> None:
        self._send(data, submit=False)

    def wait(self) -> int:
        if self.exit_status is not None: return self.exit_status
        if self.pid is None: return 0
        _, status = os.waitpid(self.pid, 0)
        self.exit_status = self._decode_status(status)
        return self.exit_status

    def terminate(self) -> None:
        if self.pid:
            try: os.kill(self.pid, signal.SIGHUP)
            except ProcessLookupError: pass

    def close(self) -> None:
        for client in list(self._control_clients):
            try: client.close()
            except OSError: pass
        self._control_clients.clear()
        
        if self._control_server:
            try: self._control_server.close()
            except OSError: pass
            self._control_server = None
            
        if self.control_socket_path:
            try: os.unlink(self.control_socket_path)
            except FileNotFoundError: pass
            
        if self.master_fd is not None:
            try: os.close(self.master_fd)
            except OSError: pass
            self.master_fd = None

    def set_event_writer(self, event_writer: Callable[[str, dict[str, object]], None] | None) -> None:
        self.event_writer = event_writer

    def _read_master_chunk(self) -> bytes:
        if self.master_fd is None: return b""
        try: return os.read(self.master_fd, 4096)
        except OSError: return b""

    def _process_exited(self) -> bool:
        if self.pid is None: return True
        result, status = os.waitpid(self.pid, os.WNOHANG)
        if result != self.pid: return False
        self.exit_status = self._decode_status(status)
        return True

    def _normalize(self, buffer: bytearray) -> str:
        text = buffer.decode("utf-8", errors="replace").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
        return ANSI_CSI_RE.sub("", ANSI_OSC_RE.sub("", text))

    def _frame_from_buffer(self, buffer: bytearray, *, reason: str, boundary: str = "") -> Frame:
        return Frame(
            text=self._normalize(buffer),
            reason=reason,
            boundary=boundary,
            raw_text=buffer.decode("utf-8", errors="replace").replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n"),
        )

    def _start_control_server(self) -> None:
        if not self.control_socket_path: return
        try: os.unlink(self.control_socket_path)
        except FileNotFoundError: pass
        self._control_server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._control_server.bind(self.control_socket_path)
        self._control_server.listen()
        self._control_server.setblocking(False)

    def _accept_control_client(self) -> None:
        if not self._control_server: return
        client, _ = self._control_server.accept()
        client.setblocking(False)
        self._control_clients[client] = bytearray()

    def _consume_control_commands(self, readable: list[object]) -> str | None:
        state = None
        for client in list(self._control_clients):
            if client not in readable: continue
            try:
                if not (data := client.recv(4096)):
                    client.close()
                    del self._control_clients[client]
                    continue
            except BlockingIOError: continue

            buffer = self._control_clients[client] + data
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                if update := self._handle_control_command(line.decode("utf-8", "replace").strip()):
                    state = update
            self._control_clients[client] = bytearray(buffer)
        return state

    def _handle_control_command(self, command: str) -> str | None:
        if command == "pause_turn":
            self._pause_count += 1
            return "paused" if self._pause_count == 1 else None
        if command == "resume_turn" and self._pause_count > 0:
            self._pause_count -= 1
            return "resumed" if self._pause_count == 0 else None
        if command == "shutdown":
            self._shutdown_requested = True
            return "shutdown"
        return None

    def _send(self, data: bytes, submit: bool) -> None:
        if not data or self.master_fd is None: return
        
        self._pending_submit_echo = submit
        self._pending_submit_echo_bytes = data.replace(b"\n", b"\r\n") if submit else b""
        display_text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        self._record_event("tty.input", data, display_chunk=display_text.encode("utf-8"))
        os.write(self.master_fd, data)

    def _strip_submit_echo(self, chunk: bytes) -> bytes:
        if not self._pending_submit_echo: return chunk

        chunk = SUBMIT_ECHO_PREFIX_RE.sub(b"", chunk, count=1)
        if self._pending_submit_echo_bytes and chunk:
            expected = self._pending_submit_echo_bytes
            if match_len := len(os.path.commonprefix([chunk, expected])):
                chunk, self._pending_submit_echo_bytes = chunk[match_len:], expected[match_len:]
            else:
                self._pending_submit_echo_bytes = b""

        chunk = SUBMIT_ECHO_PREFIX_RE.sub(b"", chunk, count=1)
        self._pending_submit_echo = bool(self._pending_submit_echo_bytes)
        return chunk

    def _record_event(self, event_type: str, chunk: bytes, display_chunk: bytes | None = None) -> None:
        if self.event_writer and chunk:
            self.event_writer(event_type, {"raw_text": (display_chunk or chunk).decode("utf-8", errors="replace")})

    @staticmethod
    def _decode_status(status: int) -> int:
        if os.WIFEXITED(status): return os.WEXITSTATUS(status)
        if os.WIFSIGNALED(status): return 128 + os.WTERMSIG(status)
        return 1
