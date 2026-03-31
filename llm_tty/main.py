from __future__ import annotations

import argparse
import json
import os
from queue import Empty
import shlex
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector
from .environment import EnvironmentSpec
from .llm_client import LLMError
from .pty_bridge import ANSI_CSI_RE, ANSI_OSC_RE
from .runtime import create_session_runtime
from .session_store import SessionStore, generate_session_id
from .tell_server import TellHub, TellServer
from .turn_control import TurnControlClient
from .tui import TUI

PRINT_PROMPT_DETECTOR = PromptDetector(HARD_BOUNDARY_PATTERNS)
REPLAYABLE_EVENT_TYPES = {"tty.input", "tty.output", "runtime.error"}


def parse_tell_endpoint() -> tuple[str, int, str]:
    value = os.environ.get("LLM_TTY_TELL_URL", "").strip()
    if not value: raise RuntimeError("LLM_TTY_TELL_URL is required")
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.hostname: raise RuntimeError("LLM_TTY_TELL_URL must be a full URL with scheme and host")
    try: port = parsed.port
    except ValueError: raise RuntimeError("LLM_TTY_TELL_URL must include a valid explicit port")
    if port is None or not (0 < port < 65536): raise RuntimeError("LLM_TTY_TELL_URL port must be explicitly set between 1 and 65535")
    return parsed.hostname, port, value


def describe_launcher(command: str, tell_host: str, tell_port: int, tell_url: str) -> EnvironmentSpec:
    shell = os.environ.get("SHELL", "/bin/bash")
    launcher_env = {"LLM_TTY_TELL_HOST": tell_host, "LLM_TTY_TELL_PORT": str(tell_port), "LLM_TTY_TELL_URL": tell_url, "SHELL": shell}
    result = subprocess.run(
        [shell, "-lc", command], capture_output=True, text=True, check=True,
        env={**os.environ, **launcher_env, "LLM_TTY_LAUNCHER_MODE": "describe"}
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"launcher describe output must be valid JSON: {result.stdout!r}") from exc
        
    if missing := {"display_name", "interactive_startup", "tell_server_host"} - payload.keys():
        raise RuntimeError(f"launcher describe output missing fields: {sorted(missing)}")
        
    return EnvironmentSpec(
        command=[shell, "-lc", command],
        env=launcher_env,
        display_name=str(payload["display_name"]),
        interactive_startup=bool(payload["interactive_startup"]),
        tell_server_host=str(payload["tell_server_host"]),
        ready_command=(None if payload.get("ready_command") in {None, ""} else str(payload["ready_command"])),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llm-tty", description="llm-tty - starts an interactive session by default")
    subparsers = parser.add_subparsers(dest="command")

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--launcher", help="Startup command/script that creates the execution environment.")
    common.add_argument("--system-file", help="Override the system prompt file path.")
    common.add_argument("--compact-file", help="Override the compact prompt file path.")
    common.add_argument("--suppress-print-tell-message", action="append", default=[], help="In print mode, do not echo tell messages that exactly match this value.")
    common.add_argument("-p", "--print", action="store_true", dest="print_mode", help="Print tty output and exit when the session ends or tell is triggered.")

    run_parser = subparsers.add_parser("run", parents=[common], help="Start a new session.")
    run_parser.add_argument("prompt", nargs="?", default="", help="Your prompt")

    resume_parser = subparsers.add_parser("resume", parents=[common], help="Resume from a saved session directory.")
    resume_parser.add_argument("session_id", help="Session id under session/<session_id>.")
    resume_parser.add_argument("prompt", nargs="?", default="", help="Optional new user prompt for the resumed session.")
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"run", "resume", "-h", "--help"}:
        argv.insert(0, "run")
    args = build_parser().parse_args(argv)
    if args.command is None:
        args.command = "run"
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    project_root = Path(__file__).resolve().parent.parent
    session_id = args.session_id if args.command == "resume" else generate_session_id()
    session_dir = project_root / "session" / session_id
    if args.command == "resume" and not session_dir.exists():
        raise RuntimeError(f"session not found: {session_id}")
    session_store = SessionStore(project_root / "session", session_id)
    prior_events = [event for event in session_store.load_events() if str(event.get("type", "")) in REPLAYABLE_EVENT_TYPES] if args.command == "resume" else []
    prior_context = session_store.load_context() if args.command == "resume" else []
    if args.command == "resume" and not prior_context:
        raise RuntimeError(f"session has no saved context: {session_id}")
    tell_hub = TellHub()
    tell_host, tell_port, tell_url = parse_tell_endpoint()
    launcher_command = args.launcher.strip() if args.launcher else shlex.quote(str(project_root / "bin" / "start-local.sh"))
    environment = describe_launcher(launcher_command, tell_host, tell_port, tell_url)
    control_socket_path = str(session_store.session_dir / "pty-control.sock")
    
    runtime = create_session_runtime(
        environment=environment,
        project_root=project_root,
        session_store=session_store,
        control_socket_path=control_socket_path,
        system_prompt_path=(Path(args.system_file).resolve() if args.system_file else None),
        compact_prompt_path=(Path(args.compact_file).resolve() if args.compact_file else None),
        initial_messages=(prior_context or None),
        initial_messages_persisted=bool(prior_context),
    )
    control_client = TurnControlClient(control_socket_path)
    stop_on_tell = threading.Event()
    
    tell_server = TellServer(
        hub=tell_hub, port=tell_port, host=environment.tell_server_host, control_client=control_client,
        request_reply=(_print_mode_tell_handler(stop_on_tell, runtime, set(args.suppress_print_tell_message)) if args.print_mode else None)
    )
    tell_server.start()

    try:
        if not args.print_mode: os.write(sys.stdout.fileno(), stream_boundary("begin", session_id))
        _replay_history(session_store.event_queue, prior_events)
        if args.print_mode:
            _drain_print_events(sys.stdout.fileno(), session_store.event_queue, include_input=True)
        if (startup_exit_code := runtime.complete_startup()) is not None:
            return startup_exit_code

        exit_code, worker_error = 1, None
        def worker() -> None:
            nonlocal exit_code, worker_error
            try: exit_code = runtime.run(args.prompt, use_ready_command=(args.command != "resume"))
            except BaseException as exc:
                worker_error = exc
                session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        if args.print_mode:
            stdout_fd = sys.stdout.fileno()
            while thread.is_alive():
                _drain_print_events(stdout_fd, session_store.event_queue)
                if stop_on_tell.is_set(): runtime.request_stop(0)
                thread.join(timeout=0.05)
            _drain_print_events(stdout_fd, session_store.event_queue)
        else:
            ui = TUI(session_id=session_id, event_queue=session_store.event_queue, tell_hub=tell_hub)
            if not ui.run():
                ui.stop()
                return 130
            thread.join()

        if worker_error: raise worker_error
        return 0 if args.print_mode and stop_on_tell.is_set() else exit_code
    finally:
        runtime.close()
        tell_server.close()
        if not args.print_mode: os.write(sys.stdout.fileno(), stream_boundary("end", session_id))


def stream_boundary(kind: str, session_id: str) -> bytes:
    return f"{'' if kind == 'begin' else '\n'}----- llm-tty {kind}: {session_id} -----\n".encode("utf-8")


def _drain_print_events(stdout_fd: int, event_queue, include_input: bool = False) -> None:
    while True:
        try: event = event_queue.get_nowait()
        except Empty: return
        _write_print_event(stdout_fd, event, include_input=include_input)


def _write_print_event(stdout_fd: int, event: dict[str, object], include_input: bool = False) -> None:
    event_type, data = str(event.get("type", "")), event.get("data", {})
    if not isinstance(data, dict):
        return
    if event_type == "tty.output" and (text := str(data.get("raw_text") or "")):
        if _should_print_raw_output(text):
            os.write(stdout_fd, text.encode("utf-8"))
    elif include_input and event_type == "tty.input" and (text := str(data.get("raw_text") or "")):
        os.write(stdout_fd, text.encode("utf-8"))
    elif event_type == "runtime.error" and (text := str(data.get("text") or "").strip()):
        os.write(stdout_fd, f"\n[llm-tty] runtime error: {text}\n".encode("utf-8"))


def _replay_history(event_queue, events: list[dict[str, object]]) -> None:
    for event in events:
        event_queue.put(event)


def _print_mode_tell_handler(stop_on_tell: threading.Event, runtime, suppress_messages: set[str]):
    stdout_fd = sys.stdout.fileno()
    def handle(message: str) -> str:
        if message not in suppress_messages:
            os.write(stdout_fd, (message if message.endswith("\n") else f"{message}\n").encode("utf-8"))
        stop_on_tell.set()
        runtime.request_stop(0)
        return ""
    return handle


def _should_print_raw_output(raw_text: str) -> bool:
    normalized = raw_text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    normalized = ANSI_CSI_RE.sub("", ANSI_OSC_RE.sub("", normalized))
    if not normalized.strip(): return False
    stripped = normalized.strip("\n")
    return not ("\n" not in stripped and PRINT_PROMPT_DETECTOR.detect(stripped) == stripped)


def _friendly_error_message(exc: BaseException) -> str:
    if isinstance(exc, subprocess.CalledProcessError):
        detail = (exc.stderr or exc.stdout or "").strip()
        return f"launcher describe failed: {detail}" if detail else "launcher describe failed"
    msg = str(exc)
    if msg == "LLM_TTY_TELL_URL is required": return "Missing configuration: set LLM_TTY_TELL_URL, for example `export LLM_TTY_TELL_URL=http://127.0.0.1:9595`."
    if msg.startswith("LLM_TTY_TELL_URL must be a full URL"): return "Invalid configuration: LLM_TTY_TELL_URL must be a full URL, for example `http://127.0.0.1:9595`."
    if "LLM_TTY_TELL_URL must include" in msg: return "Invalid configuration: LLM_TTY_TELL_URL must include a valid explicit port."
    if msg in {"LLM_API_KEY is required", "LLM_MODEL is required"}: return f"Missing configuration: set {msg.split()[0]}."
    return msg


def cli_main() -> int:
    try: return main()
    except KeyboardInterrupt: return 130
    except (RuntimeError, LLMError, subprocess.CalledProcessError) as exc:
        print(_friendly_error_message(exc), file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(cli_main())
