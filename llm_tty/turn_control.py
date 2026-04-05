from __future__ import annotations

import socket

PAUSE_TURN = "pause_turn\n"
RESUME_TURN = "resume_turn\n"
SHUTDOWN = "shutdown\n"


class TurnControlClient:
    def __init__(self, socket_path: str) -> None:
        self.socket_path = socket_path

    def pause_turn(self) -> None:
        self._send(PAUSE_TURN)

    def resume_turn(self) -> None:
        self._send(RESUME_TURN)

    def shutdown(self) -> None:
        self._send(SHUTDOWN)

    def _send(self, command: str) -> None:
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            try:
                client.connect(self.socket_path)
                client.sendall(command.encode("utf-8"))
            except OSError:
                return
        finally:
            client.close()
