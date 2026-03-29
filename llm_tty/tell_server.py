from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import socket
from threading import Thread
from typing import Callable
from urllib.parse import parse_qs


class TellServer:
    def __init__(self, ask_user: Callable[[str], str], port: int = 9595) -> None:
        self.ask_user = ask_user
        self.port = port
        self._servers: list[ThreadingHTTPServer] = []
        self._threads: list[Thread] = []
        handler = self._build_handler()

        primary = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self.port = primary.server_address[1]
        self._servers.append(primary)
        if socket.has_ipv6:
            try:
                class IPv6Server(ThreadingHTTPServer):
                    address_family = socket.AF_INET6

                self._servers.append(IPv6Server(("::1", self.port), handler))
            except OSError:
                pass

    def start(self) -> None:
        for server in self._servers:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self._threads.append(thread)

    def close(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()
        for thread in self._threads:
            thread.join(timeout=1)

    def _build_handler(self) -> type[BaseHTTPRequestHandler]:
        ask_user = self.ask_user

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                tell = parse_qs(body).get("tell", [""])[0]
                if not tell:
                    self.send_error(HTTPStatus.BAD_REQUEST, "missing tell")
                    return

                reply = ask_user(tell)
                payload = (reply if reply.endswith("\n") else f"{reply}\n").encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A003
                return

        return Handler
