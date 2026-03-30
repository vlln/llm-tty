from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.pty_bridge import Frame
from llm_tty.runtime import run_session, truncate_after_escape
from llm_tty.session_store import SessionStore
from llm_tty.tell_server import TellHub


class FakeTellServer:
    instances: list["FakeTellServer"] = []

    def __init__(self, hub: TellHub, port: int = 0, host: str = "127.0.0.1") -> None:
        self.hub = hub
        self.host = host
        self.port = port or 43123
        self.started = False
        self.closed = False
        self.__class__.instances.append(self)

    def start(self) -> None:
        self.started = True

    def close(self) -> None:
        self.closed = True


class FakeBridge:
    def __init__(self, command, env=None, cwd=None, event_writer=None, idle_timeout_ms=200, max_frame_ms=5000) -> None:
        self.command = command
        self.env = env or {}
        self.cwd = cwd
        self.event_writer = event_writer
        self.started = False
        self.terminated = False
        self.closed = False

    def start(self) -> None:
        self.started = True

    def read_frame(self, boundary_checker=None) -> Frame:  # type: ignore[no-untyped-def]
        return Frame(text="", reason="eof")

    def terminate(self) -> None:
        self.terminated = True

    def close(self) -> None:
        self.closed = True


class FakeLLMClient:
    def __init__(self) -> None:
        pass


class RuntimeTest(unittest.TestCase):
    def test_truncate_after_tell_drops_following_commands(self) -> None:
        reply, wait = truncate_after_escape(
            'curl -X POST "$LLM_TTY_TELL_URL" -d "tell=hello"\nexit\npwd'
            ,
            "tell=",
        )

        self.assertEqual(reply, 'curl -X POST "$LLM_TTY_TELL_URL" -d "tell=hello"')
        self.assertTrue(wait)

    def test_run_session_rebinds_tell_server_for_docker_environment(self) -> None:
        FakeTellServer.instances = []
        project_root = Path("/home/vlln/Project/llm-tty")

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.TellServer", FakeTellServer),
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                exit_code = run_session(
                    prompt="/exit",
                    env_name="docker",
                    program=None,
                    bootstrap=None,
                    cwd="/workspace",
                    docker_container="devbox",
                    docker_tell_host="172.17.0.1",
                    ssh_host=None,
                    ssh_launcher=None,
                    ssh_control_path=None,
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )

        self.assertEqual(exit_code, 0)
        self.assertEqual(len(FakeTellServer.instances), 2)
        first, second = FakeTellServer.instances
        self.assertEqual(first.host, "127.0.0.1")
        self.assertEqual(second.host, "0.0.0.0")
        self.assertEqual(first.port, second.port)
        self.assertTrue(first.closed)
        self.assertTrue(second.started)
        self.assertTrue(second.closed)


if __name__ == "__main__":
    unittest.main()
