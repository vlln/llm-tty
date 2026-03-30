from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.environment import EnvironmentSpec
from llm_tty.pty_bridge import Frame
from llm_tty.runtime import create_session_runtime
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
        self.handoff_calls = 0
        self.read_calls = 0
        self.sent_texts: list[str] = []

    def start(self) -> None:
        self.started = True

    def read_frame(self, boundary_checker=None) -> Frame:  # type: ignore[no-untyped-def]
        self.read_calls += 1
        return Frame(text="", reason="eof")

    def handoff_stdio_until_boundary(self, boundary_checker=None) -> Frame:  # type: ignore[no-untyped-def]
        self.handoff_calls += 1
        return Frame(text="user@host:~$ ", reason="boundary", boundary="user@host:~$ ")

    def set_event_writer(self, event_writer) -> None:  # type: ignore[no-untyped-def]
        self.event_writer = event_writer

    def terminate(self) -> None:
        self.terminated = True

    def close(self) -> None:
        self.closed = True

    def wait(self) -> int:
        return 0

    def send_text(self, text: str) -> None:
        self.sent_texts.append(text)

    def send_bytes(self, data: bytes) -> None:
        pass


class FakeLLMClient:
    def complete(self, messages) -> str:  # type: ignore[no-untyped-def]
        return ""


class FakeLLMReplyClient:
    def __init__(self, reply: str) -> None:
        self.reply = reply

    def complete(self, messages) -> str:  # type: ignore[no-untyped-def]
        return self.reply


class RuntimeTest(unittest.TestCase):
    def test_create_session_runtime_rebinds_tell_server_for_launcher_environment(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./scripts/start-remote-env.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
            display_name="launcher",
            prompt_text="prompt",
            interactive_startup=True,
            tell_server_host="0.0.0.0",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub(), host="0.0.0.0"),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                runtime.close()

        self.assertEqual(runtime.environment, environment)
        self.assertEqual(
            runtime.bridge.env,
            {
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
        )

    def test_launcher_startup_uses_interactive_handoff(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-ssh.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
            display_name="launcher",
            prompt_text="prompt",
            interactive_startup=True,
            tell_server_host="0.0.0.0",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: FakeLLMReplyClient("pwd")),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub(), host="0.0.0.0"),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                runtime.complete_startup()
                runtime.close()

        self.assertEqual(runtime.bridge.handoff_calls, 1)
        self.assertEqual(runtime.bridge.read_calls, 0)
        self.assertEqual(runtime.current_prompt, "user@host:~$ ")

    def test_interactive_startup_does_not_depend_on_display_name(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-ssh.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
            display_name="custom-env",
            prompt_text="prompt",
            interactive_startup=True,
            tell_server_host="0.0.0.0",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: FakeLLMReplyClient("pwd")),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub(), host="0.0.0.0"),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                runtime.complete_startup()
                runtime.close()

        self.assertEqual(runtime.bridge.handoff_calls, 1)
        self.assertEqual(runtime.bridge.read_calls, 0)

    def test_local_startup_reads_first_frame_without_handoff(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
            prompt_text="prompt",
            interactive_startup=False,
            tell_server_host="127.0.0.1",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub()),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                runtime.complete_startup()
                runtime.close()

        self.assertEqual(runtime.bridge.handoff_calls, 0)
        self.assertEqual(runtime.bridge.read_calls, 1)

    def test_empty_prompt_sends_ready_command_before_llm_turn(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        ready_command = 'curl -X POST "$LLM_TTY_TELL_URL" -d "tell=startup"'
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
            prompt_text="prompt",
            interactive_startup=False,
            tell_server_host="127.0.0.1",
            ready_command=ready_command,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub()),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                exit_code = runtime.run("")

        self.assertEqual(exit_code, 0)
        self.assertEqual(runtime.bridge.sent_texts, [ready_command])

    def test_empty_prompt_does_not_send_ready_command_for_custom_launcher(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./custom-launcher"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
            display_name="launcher",
            prompt_text="prompt",
            interactive_startup=True,
            tell_server_host="0.0.0.0",
            ready_command=None,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    tell_server=FakeTellServer(TellHub(), host="0.0.0.0"),
                    project_root=project_root,
                    tell_hub=TellHub(),
                    session_store=session_store,
                )
                exit_code = runtime.run("")

        self.assertIsNone(environment.ready_command)
        self.assertEqual(exit_code, 1)
        self.assertEqual(runtime.bridge.sent_texts, [])


if __name__ == "__main__":
    unittest.main()
