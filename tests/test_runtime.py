from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.environment import EnvironmentSpec, SHELL_BLOCK_SUBMIT_MODE, shell_block_command
from llm_tty.llm_client import LLMError
from llm_tty.pty_bridge import Frame
from llm_tty.compact import CompactSettings
from llm_tty.runtime import create_session_runtime
from llm_tty.session_store import SessionStore


class FakeBridge:
    def __init__(self, command, env=None, cwd=None, event_writer=None, idle_timeout_ms=200, max_frame_ms=5000, control_socket_path=None) -> None:
        self.command = command
        self.env = env or {}
        self.cwd = cwd
        self.event_writer = event_writer
        self.control_socket_path = control_socket_path
        self.started = False
        self.terminated = False
        self.closed = False
        self.handoff_calls = 0
        self.read_calls = 0
        self.sent_texts: list[str] = []
        self.wait_result = 0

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
        return self.wait_result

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
        self.calls = 0

    def complete(self, messages) -> str:  # type: ignore[no-untyped-def]
        self.calls += 1
        return self.reply


class FlakyLLMClient:
    def __init__(self) -> None:
        self.calls = 0

    def complete(self, messages) -> str:  # type: ignore[no-untyped-def]
        self.calls += 1
        raise LLMError("empty assistant content")


class FlakyCompactLLMClient:
    def __init__(self, compact_prompt: str) -> None:
        self.compact_prompt = compact_prompt
        self.summary_calls = 0

    def complete(self, messages) -> str:  # type: ignore[no-untyped-def]
        if messages and messages[0]["role"] == "system" and messages[0]["content"] == self.compact_prompt:
            self.summary_calls += 1
            if self.summary_calls < 5:
                raise LLMError("chat completion failed: 502 upstream error")
            return "summary ok"
        return "/exit"


class RuntimeTest(unittest.TestCase):
    def test_record_bridge_event_persists_tty_input_fact(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime._record_bridge_event("tty.input", {"raw_text": 'tell "ready"\r\n'})
                persisted = session_store.load_events()
                runtime.close()

        self.assertEqual(persisted[-1]["type"], "tty.input")
        self.assertEqual(persisted[-1]["data"]["raw_text"], 'tell "ready"\r\n')

    def test_process_turn_keeps_shell_echo_in_context(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime._read_turn = lambda expect_prompt: type("Turn", (), {"output": 'tell "ready"\n\n', "prompt": "user@host:~$ ", "exit_code": None})()  # type: ignore[assignment]
                runtime._process_turn(expect_prompt=True)
                messages = runtime.context.messages()
                runtime.close()

        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[1]["role"], "user")
        self.assertEqual(messages[1]["content"], 'tell "ready"\n\n')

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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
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

    def test_create_session_runtime_supports_override_prompt_files(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            system_path = Path(tmpdir) / "SYSTEM.md"
            compact_path = Path(tmpdir) / "COMPACT.md"
            system_path.write_text("custom system", encoding="utf-8")
            compact_path.write_text("custom compact", encoding="utf-8")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                    system_prompt_path=system_path,
                    compact_prompt_path=compact_path,
                )
                messages = runtime.context.messages()
                runtime.close()

        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[0]["content"], "custom system")

    def test_create_session_runtime_can_resume_from_persisted_context_without_duplicating_it(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            session_store.append_context("system", "persisted system")
            session_store.append_context("user", "persisted user")
            before = session_store.context_path.read_text(encoding="utf-8")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                    initial_messages=session_store.load_context(),
                    initial_messages_persisted=True,
                )
                messages = runtime.context.messages()
                runtime.close()
            after = session_store.context_path.read_text(encoding="utf-8")

        self.assertEqual(messages, [{"role": "system", "content": "persisted system"}, {"role": "user", "content": "persisted user"}])
        self.assertEqual(before, after)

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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime.complete_startup()
                runtime.close()

        self.assertEqual(runtime.bridge.handoff_calls, 0)
        self.assertEqual(runtime.bridge.read_calls, 1)

    def test_local_startup_replays_initial_frame_into_event_stream(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime.bridge.read_frame = lambda boundary_checker=None: Frame(  # type: ignore[assignment]
                    text="user@host:~$ ",
                    reason="boundary",
                    boundary="user@host:~$ ",
                    raw_text="\x1b[32muser@host\x1b[0m:~$ ",
                )
                runtime.complete_startup()
                startup_event = session_store.event_queue.get_nowait()
                replay_event = session_store.event_queue.get_nowait()
                runtime.close()

        self.assertEqual(startup_event["type"], "session.started")
        self.assertEqual(replay_event["type"], "tty.output")
        self.assertEqual(replay_event["data"]["raw_text"], "\x1b[32muser@host\x1b[0m:~$ ")
        self.assertEqual(replay_event["data"]["clean_text"], "user@host:~$ ")

    def test_empty_prompt_sends_ready_command_before_llm_turn(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        ready_command = 'tell "startup"'
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                exit_code = runtime.run("")

        self.assertEqual(exit_code, 0)
        self.assertEqual(runtime.bridge.sent_texts, [ready_command])

    def test_multiline_reply_is_submitted_as_shell_block_when_environment_requires_it(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
            submit_mode=SHELL_BLOCK_SUBMIT_MODE,
        )

        reply = "cat > /tmp/test.qdp <<'EOF'\nread serr 1 2\nEOF\ncat /tmp/test.qdp"

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: FakeLLMReplyClient(reply)),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime._process_turn = lambda expect_prompt=True: 0  # type: ignore[assignment]
                exit_code = runtime.run("fix it")

        self.assertEqual(exit_code, 0)
        self.assertEqual(runtime.bridge.sent_texts, [shell_block_command(reply)])

    def test_resume_mode_can_skip_ready_command(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        ready_command = 'tell "startup"'
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", str(project_root / "bin" / "start-local.sh")],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
            interactive_startup=False,
            tell_server_host="127.0.0.1",
            ready_command=ready_command,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: FakeLLMReplyClient("/exit")),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                exit_code = runtime.run("", use_ready_command=False)

        self.assertEqual(exit_code, 0)
        self.assertEqual(runtime.bridge.sent_texts, ["/exit"])

    def test_request_stop_overrides_exit_code_after_bridge_shutdown(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./custom-launcher"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://example.test/tell",
            },
            display_name="launcher",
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
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime.bridge.wait_result = 129
                runtime.request_stop(0)
                turn = runtime._read_turn(expect_prompt=True)
                runtime.close()

        self.assertEqual(turn.exit_code, 0)

    def test_read_turn_waits_for_prompt_when_prompt_is_expected(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                frames = iter(
                    [
                        Frame(text='tell "startup"\n', reason="idle"),
                        Frame(text="user@host:~$ ", reason="boundary", boundary="user@host:~$ "),
                    ]
                )
                runtime.bridge.read_frame = lambda boundary_checker=None: next(frames)  # type: ignore[assignment]
                turn = runtime._read_turn(expect_prompt=True)
                runtime.close()

        self.assertEqual(turn.output, 'tell "startup"\n\nuser@host:~$ ')
        self.assertEqual(turn.prompt, "user@host:~$ ")

    def test_read_turn_uses_long_idle_as_fallback_when_prompt_does_not_return(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                runtime.current_prompt = "(testbed) root@host:/workspace# "
                frames = iter(
                    [
                        Frame(text="diff header\n", reason="idle"),
                        Frame(text="", reason="idle"),
                    ]
                )
                runtime.bridge.read_frame = lambda boundary_checker=None: next(frames)  # type: ignore[assignment]
                turn = runtime._read_turn(expect_prompt=True)
                runtime.close()

        self.assertEqual(turn.output, "diff header\n")
        self.assertEqual(turn.prompt, "(testbed) root@host:/workspace# ")

    def test_read_turn_non_interactive_mode_ignores_idle_fallback_until_prompt(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
            interactive_foreground=False,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                frames = iter(
                    [
                        Frame(text="long quiet build\n", reason="idle"),
                        Frame(text="", reason="idle"),
                        Frame(text="user@host:~$ ", reason="boundary", boundary="user@host:~$ "),
                    ]
                )
                runtime.bridge.read_frame = lambda boundary_checker=None: next(frames)  # type: ignore[assignment]
                turn = runtime._read_turn(expect_prompt=True)
                runtime.close()

        self.assertEqual(turn.output, "long quiet build\n\nuser@host:~$ ")
        self.assertEqual(turn.prompt, "user@host:~$ ")

    def test_read_turn_returns_immediately_when_prompt_arrives_without_waiting_for_idle(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", FakeLLMClient),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                calls = 0

                def read_frame(boundary_checker=None):  # type: ignore[no-untyped-def]
                    nonlocal calls
                    calls += 1
                    if calls > 1:
                        raise AssertionError("read_turn waited for an extra frame after prompt returned")
                    return Frame(text="ok\nuser@host:~$ ", reason="boundary", boundary="user@host:~$ ")

                runtime.bridge.read_frame = read_frame  # type: ignore[assignment]
                turn = runtime._read_turn(expect_prompt=True)
                runtime.close()

        self.assertEqual(calls, 1)
        self.assertEqual(turn.output, "ok\nuser@host:~$ ")
        self.assertEqual(turn.prompt, "user@host:~$ ")

    def test_runtime_retries_llm_failures_five_times_before_failing(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            flaky_client = FlakyLLMClient()
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: flaky_client),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )
                exit_code = runtime.run("inspect")

        self.assertEqual(exit_code, 1)
        self.assertEqual(flaky_client.calls, 5)

    def test_request_stop_prevents_any_further_completion_after_turn_returns(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            reply_client = FakeLLMReplyClient("pwd")
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: reply_client),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                )

                def process_turn(expect_prompt=True):  # type: ignore[no-untyped-def]
                    runtime.request_stop(0)
                    return None

                runtime._process_turn = process_turn  # type: ignore[assignment]
                exit_code = runtime.run("inspect")

        self.assertEqual(exit_code, 0)
        self.assertEqual(reply_client.calls, 1)

    def test_context_compaction_retries_llm_failures_five_times(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        environment = EnvironmentSpec(
            command=["/bin/bash", "-lc", "./bin/start-local.sh"],
            env={
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
            },
            display_name="local",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            session_store = SessionStore(Path(tmpdir), "runtime-test")
            compact_path = Path(tmpdir) / "COMPACT.md"
            compact_prompt = "compact prompt"
            compact_path.write_text(compact_prompt, encoding="utf-8")
            flaky_client = FlakyCompactLLMClient(compact_prompt)
            with (
                patch("llm_tty.runtime.PTYBridge", FakeBridge),
                patch("llm_tty.runtime.LLMClient", lambda: flaky_client),
                patch("llm_tty.runtime.load_compact_settings", lambda model: CompactSettings(context_window_tokens=None, trigger_ratio=0.6, fallback_char_threshold=1)),
            ):
                runtime = create_session_runtime(
                    environment=environment,
                    project_root=project_root,
                    session_store=session_store,
                    control_socket_path=str(Path(tmpdir) / "pty-control.sock"),
                    compact_prompt_path=compact_path,
                )
                for index in range(12):
                    runtime.context.append("user", f"user message {index}")
                    runtime.context.append("assistant", f"assistant message {index}")
                runtime.context.compact_if_needed()
                messages = runtime.context.messages()
                runtime.close()

        self.assertEqual(flaky_client.summary_calls, 5)
        self.assertIn("[Summary]\nsummary ok", [message["content"] for message in messages])

if __name__ == "__main__":
    unittest.main()
