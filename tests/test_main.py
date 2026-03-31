import os
import queue
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.main import (
    _drain_print_events,
    _normalize_terminal_text,
    _print_mode_tell_handler,
    _should_print_raw_output,
    default_launcher_command,
    describe_launcher,
    launcher_environment,
    parse_tell_endpoint,
    stream_boundary,
)


class MainTest(unittest.TestCase):
    def test_default_launcher_command_points_to_builtin_local_script(self) -> None:
        project_root = Path("/home/vlln/Project/llm-tty")
        self.assertEqual(default_launcher_command(project_root), "/home/vlln/Project/llm-tty/bin/start-local.sh")

    @patch.dict(os.environ, {"SHELL": "/bin/bash", "LLM_TTY_TELL_URL": "http://127.0.0.1:43123"}, clear=False)
    def test_describe_launcher_uses_launcher_metadata_instead_of_main_defaults(self) -> None:
        environment = describe_launcher(default_launcher_command(Path("/home/vlln/Project/llm-tty")), "127.0.0.1", 43123, "http://127.0.0.1:43123")

        self.assertEqual(environment.command, ["/bin/bash", "-lc", "/home/vlln/Project/llm-tty/bin/start-local.sh"])
        self.assertEqual(
            environment.env,
            {
                "LLM_TTY_TELL_HOST": "127.0.0.1",
                "LLM_TTY_TELL_PORT": "43123",
                "LLM_TTY_TELL_URL": "http://127.0.0.1:43123",
                "SHELL": "/bin/bash",
            },
        )
        self.assertEqual(environment.display_name, "local")
        self.assertTrue(environment.prompt_text.startswith("当前执行环境是一个交互 shell"))
        self.assertFalse(environment.interactive_startup)
        self.assertEqual(environment.tell_server_host, "127.0.0.1")
        self.assertEqual(environment.ready_command, 'tell "环境已就绪，等待指令"')

    @patch.dict(os.environ, {"SHELL": "/bin/bash"}, clear=False)
    def test_launcher_environment_only_injects_transport_coordinates(self) -> None:
        self.assertEqual(
            launcher_environment(tell_host="example.test", tell_port=9999, tell_url="http://example.test:9999/tell"),
            {
                "LLM_TTY_TELL_HOST": "example.test",
                "LLM_TTY_TELL_PORT": "9999",
                "LLM_TTY_TELL_URL": "http://example.test:9999/tell",
                "SHELL": "/bin/bash",
            },
        )

    @patch.dict(os.environ, {"LLM_TTY_TELL_URL": "http://127.0.0.1:9595"}, clear=False)
    def test_parse_tell_endpoint_reads_port_from_url(self) -> None:
        self.assertEqual(parse_tell_endpoint(), ("127.0.0.1", 9595, "http://127.0.0.1:9595"))

    @patch.dict(os.environ, {"LLM_TTY_TELL_URL": "http://127.0.0.1"}, clear=False)
    def test_parse_tell_endpoint_requires_explicit_port(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "explicit port"):
            parse_tell_endpoint()

    def test_stream_boundary_marks_begin_and_end(self) -> None:
        self.assertEqual(stream_boundary("begin", "abc"), b"----- llm-tty begin: abc -----\n")
        self.assertEqual(stream_boundary("end", "abc"), b"\n----- llm-tty end: abc -----\n")

    @patch("llm_tty.main.os.write")
    def test_print_mode_tell_handler_prints_message_sets_stop_flag_and_returns_empty_reply(self, mock_write) -> None:
        stop_on_tell = threading.Event()
        runtime = type("RuntimeStub", (), {"requested": None, "request_stop": lambda self, code=0: setattr(self, "requested", code)})()

        self.assertEqual(_print_mode_tell_handler(stop_on_tell, runtime)("need input"), "")
        mock_write.assert_called_once_with(1, b"need input\n")
        self.assertTrue(stop_on_tell.is_set())
        self.assertEqual(runtime.requested, 0)

    @patch("llm_tty.main.os.write")
    def test_print_mode_tell_handler_can_suppress_specific_messages(self, mock_write) -> None:
        stop_on_tell = threading.Event()
        runtime = type("RuntimeStub", (), {"requested": None, "request_stop": lambda self, code=0: setattr(self, "requested", code)})()

        self.assertEqual(
            _print_mode_tell_handler(stop_on_tell, runtime, suppress_messages={"__LLM_TTY_ESCAPE__"})("__LLM_TTY_ESCAPE__"),
            "",
        )
        mock_write.assert_not_called()
        self.assertTrue(stop_on_tell.is_set())
        self.assertEqual(runtime.requested, 0)

    @patch("llm_tty.main.os.write")
    def test_drain_print_events_only_writes_tty_output_and_runtime_error(self, mock_write) -> None:
        event_queue: queue.Queue[dict[str, object]] = queue.Queue()
        event_queue.put({"type": "tty.output", "data": {"raw_text": "hello\n"}})
        event_queue.put({"type": "tty.input", "data": {"raw_text": "ignored\n"}})
        event_queue.put({"type": "runtime.error", "data": {"text": "boom"}})

        _drain_print_events(1, event_queue)

        self.assertEqual(mock_write.call_count, 2)
        self.assertEqual(mock_write.call_args_list[0].args, (1, b"hello\n"))
        self.assertEqual(mock_write.call_args_list[1].args, (1, b"\n[llm-tty] runtime error: boom\n"))

    def test_print_mode_suppresses_prompt_only_output(self) -> None:
        self.assertFalse(_should_print_raw_output("\x1b]0;title\x07\x1b[01;32muser\x1b[00m@host:~$ "))
        self.assertFalse(_should_print_raw_output("\x1b[?2004h"))
        self.assertTrue(_should_print_raw_output("vlln\r\n"))

    def test_normalize_terminal_text_strips_ansi_but_preserves_plain_output(self) -> None:
        self.assertEqual(_normalize_terminal_text("\x1b[32muser\x1b[0m@host:~$ "), "user@host:~$ ")
        self.assertEqual(_normalize_terminal_text("vlln\r\n"), "vlln\n")


if __name__ == "__main__":
    unittest.main()
