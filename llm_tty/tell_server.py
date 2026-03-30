from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Empty, Queue
import socket
from threading import Event, Thread
from urllib.parse import parse_qs


@dataclass
class TellRequest:
    message: str
    done: Event
    response: str = ""


class TellHub:
    def __init__(self) -> None:
        self._requests: Queue[TellRequest] = Queue()
        self._busy = False

    def request_reply(self, message: str) -> str:
        request = TellRequest(message=message, done=Event())
        self._busy = True  # 标记当前带外信道正在阻塞等待人类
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
        self._busy = False  # 人类回复完毕，释放阻塞
        request.done.set()

    def is_busy(self) -> bool:
        return self._busy


class TellServer:
    def __init__(self, hub: TellHub, port: int = 0, host: str = "127.0.0.1") -> None:
        self.hub = hub
        self.host = host
        self._servers: list[ThreadingHTTPServer] = []
        self._threads: list[Thread] = []
        handler = self._build_handler()

        primary = ThreadingHTTPServer((host, port), handler)
        self.port = primary.server_address[1]
        self._servers.append(primary)

        if host == "127.0.0.1" and socket.has_ipv6:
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
        hub = self.hub

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length).decode("utf-8", errors="replace")
                tell = parse_qs(body).get("tell", [""])[0]
                if not tell:
                    self.send_error(HTTPStatus.BAD_REQUEST, "missing tell")
                    return

                reply = hub.request_reply(tell)
                payload = (reply if reply.endswith("\n") else f"{reply}\n").encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format: str, *args: object) -> None:
                return

        return Handler
