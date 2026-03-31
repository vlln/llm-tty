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
        try: return self._requests.get_nowait()
        except Empty: return None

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
        self.control_client = control_client
        self._servers: list[ThreadingHTTPServer] = []
        
        reply_fn = request_reply or hub.request_reply
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                if not (tell := parse_qs(self.rfile.read(length).decode("utf-8", "replace")).get("tell", [""])[0]):
                    return self.send_error(HTTPStatus.BAD_REQUEST, "missing tell")

                if control_client: control_client.pause_turn()
                try: reply = reply_fn(tell)
                finally:
                    if control_client: control_client.resume_turn()
                
                payload = (reply if reply.endswith("\n") else f"{reply}\n").encode("utf-8")
                try:
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/plain; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except OSError: pass
            def log_message(self, *args: object) -> None: pass

        families = [(socket.AF_INET, (host, port))]
        if host == "127.0.0.1" and socket.has_ipv6:
            families.append((socket.AF_INET6, ("::1", port)))
            
        for af, addr in families:
            try:
                class Srv(ThreadingHTTPServer): address_family = af
                srv = Srv(addr, Handler)
                if not self._servers: port = srv.server_address[1]
                self._servers.append(srv)
            except OSError: pass
            
        self.port = port
        self._threads = [Thread(target=s.serve_forever, daemon=True) for s in self._servers]

    def start(self) -> None:
        for thread in self._threads: thread.start()

    def close(self) -> None:
        if self.control_client:
            try: self.control_client.shutdown()
            except OSError: pass
        for server in self._servers:
            server.shutdown()
            server.server_close()
        for thread in self._threads:
            thread.join(timeout=1)
