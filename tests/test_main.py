import os
import queue
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_tty.main import (
    _drain_print_events,
    _print_mode_tell_handler,
    _should_print_raw_output,
    _replay_history,
    describe_launcher,
    parse_args,
    parse_tell_endpoint,
    stream_boundary,
)


class MainTest(unittest.TestCase):
    def test_parse_args_defaults_to_run_command(self) -> None:
        args = parse_args(["hello"])
        self.assertEqual(args.command, "run")
        self.assertEqual(args.prompt, "hello")

    def test_parse_args_supports_explicit_run_session_id(self) -> None:
        args = parse_args(["--run-session-id", "demo-session", "hello"])
        self.assertEqual(args.command, "run")
        self.assertEqual(args.run_session_id, "demo-session")
        self.assertEqual(args.prompt, "hello")

    def test_parse_args_supports_resume_subcommand(self) -> None:
        args = parse_args(["resume", "session-1", "continue"])
        self.assertEqual(args.command, "resume")
        self.assertEqual(args.session_id, "session-1")
        self.assertEqual(args.prompt, "continue")

    @patch.dict(os.environ, {"SHELL": "/bin/bash", "LLM_TTY_TELL_URL": "http://127.0.0.1:43123"}, clear=False)
    def test_describe_launcher_uses_launcher_metadata(self) -> None:
        launcher = str(Path("/home/vlln/Project/llm-tty/bin/start-local.sh"))
        environment = describe_launcher(launcher, "127.0.0.1", 43123, "http://127.0.0.1:43123")

        self.assertEqual(environment.command, ["/bin/bash", "-lc", launcher])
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
        self.assertFalse(environment.interactive_startup)
        self.assertFalse(environment.interactive_foreground)
        self.assertEqual(environment.tell_server_host, "127.0.0.1")
        self.assertEqual(environment.ready_command, 'tell "Environment is ready. Waiting for instructions."')
        self.assertEqual(environment.submit_mode, "shell_block")

    @patch.dict(os.environ, {"LLM_TTY_TELL_URL": "http://127.0.0.1:9595"}, clear=False)
    def test_parse_tell_endpoint_reads_port_from_url(self) -> None:
        self.assertEqual(parse_tell_endpoint(), ("127.0.0.1", 9595, "http://127.0.0.1:9595"))

    @patch.dict(os.environ, {"LLM_TTY_TELL_URL": "http://127.0.0.1"}, clear=False)
    def test_parse_tell_endpoint_requires_explicit_port(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "explicitly set"):
            parse_tell_endpoint()

    def test_stream_boundary_marks_begin_and_end(self) -> None:
        self.assertEqual(stream_boundary("begin", "abc"), b"----- llm-tty begin: abc -----\n")
        self.assertEqual(stream_boundary("end", "abc"), b"\n----- llm-tty end: abc -----\n")

    @patch("llm_tty.main.os.write")
    def test_print_mode_tell_handler_prints_message_sets_stop_flag_and_returns_empty_reply(self, mock_write) -> None:
        stop_on_tell = threading.Event()
        runtime = type("RuntimeStub", (), {"requested": None, "request_stop": lambda self, code=0: setattr(self, "requested", code)})()

        self.assertEqual(_print_mode_tell_handler(stop_on_tell, runtime, suppress_messages=set())("need input"), "")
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

    def test_replay_history_requeues_events(self) -> None:
        event_queue: queue.Queue[dict[str, object]] = queue.Queue()
        events = [{"type": "tty.output", "data": {"raw_text": "hello\n"}}]

        _replay_history(event_queue, events)

        self.assertEqual(event_queue.get_nowait(), events[0])

    def test_print_mode_suppresses_prompt_only_output(self) -> None:
        self.assertFalse(_should_print_raw_output("\x1b]0;title\x07\x1b[01;32muser\x1b[00m@host:~$ "))
        self.assertFalse(_should_print_raw_output("\x1b[?2004h"))
        self.assertTrue(_should_print_raw_output("vlln\r\n"))


if __name__ == "__main__":
    unittest.main()
