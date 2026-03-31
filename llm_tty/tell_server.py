from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Empty, Queue
import socket
from threading import Event, Thread
from typing import Callable
from urllib.parse import parse_qs

from .turn_control import TurnControlClient


@dataclass
class TellRequest:
    message: str
    done: Event
    response: str = ""


class TellHub:
    def __init__(self) -> None:
        self._requests: Queue[TellRequest] = Queue()

    def request_reply(self, message: str) -> str:
        request = TellRequest(message=message, done=Event())
        self._requests.put(request)
        request.done.wait()
        return request.response

    def next_request(self) -> TellRequest | None:
        try:
            return self._requests.get_nowait()
        except Empty:
            return None

    def submit_reply(self, request: TellRequest, reply: str) -> None:
        request.response = reply
        request.done.set()


class TellServer:
    def __init__(
        self,
        hub: TellHub,
        port: int = 0,
        host: str = "127.0.0.1",
        control_client: TurnControlClient | None = None,
        request_reply: Callable[[str], str] | None = None,
    ) -> None:
        self.hub = hub
        self.host = host
        self.control_client = control_client
        self.request_reply = request_reply
        self._servers: list[ThreadingHTTPServer] = []
        self._threads: list[Thread] = []
        handler = self._build_handler()

        primary = ThreadingHTTPServer((host, port), handler)
        primary.control_client = control_client  # type: ignore[attr-defined]
        self.port = primary.server_address[1]
        self._servers.append(primary)

        if host == "127.0.0.1" and socket.has_ipv6:
            try:
                class IPv6Server(ThreadingHTTPServer):
                    address_family = socket.AF_INET6
                ipv6_server = IPv6Server(("::1", self.port), handler)
                ipv6_server.control_client = control_client  # type: ignore[attr-defined]
                self._servers.append(ipv6_server)
            except OSError:
                pass

    def start(self) -> None:
        for server in self._servers:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self._threads.append(thread)

    def close(self) -> None:
        if self.control_client is not None:
            try:
                self.control_client.shutdown()
            except OSError:
                pass
        for server in self._servers:
            server.shutdown()
            server.server_close()
        for thread in self._threads:
            thread.join(timeout=1)

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        hub = self.hub
        control_client = self.control_client
        request_reply = getattr(self, "request_reply", None) or hub.request_reply

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                if not (tell := parse_qs(body).get("tell", [""])[0]):
                    self.send_error(HTTPStatus.BAD_REQUEST, "missing tell")
                    return

                if control_client is not None:
                    control_client.pause_turn()
                try:
                    reply = request_reply(tell)
                finally:
                    if control_client is not None:
                        control_client.resume_turn()
                payload = (reply if reply.endswith("\n") else f"{reply}\n").encode("utf-8")
                self._send_payload(payload)

            def log_message(self, format: str, *args: object) -> None:
                pass

            def _send_payload(self, payload: bytes) -> None:
                try:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError:
                    pass

        return Handler
