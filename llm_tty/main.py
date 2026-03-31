from __future__ import annotations

import argparse
import json
import os
from queue import Empty
import shlex
import subprocess
import sys
import threading
from dataclasses import dataclass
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


@dataclass
class ResultHolder:
    exit_code: int = 1
    error: BaseException | None = None


PRINT_PROMPT_DETECTOR = PromptDetector(HARD_BOUNDARY_PATTERNS)


def read_configured_tell_url() -> str:
    value = os.environ.get("LLM_TTY_TELL_URL", "").strip()
    if not value:
        raise RuntimeError("LLM_TTY_TELL_URL is required")
    return value


def parse_tell_endpoint() -> tuple[str, int, str]:
    value = read_configured_tell_url()
    parsed = urlparse(value)
    if not parsed.scheme or not parsed.hostname:
        raise RuntimeError("LLM_TTY_TELL_URL must be a full URL with scheme and host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError("LLM_TTY_TELL_URL must include a valid explicit port") from exc
    if port is None:
        raise RuntimeError("LLM_TTY_TELL_URL must include an explicit port")
    if not (0 < port < 65536):
        raise RuntimeError("LLM_TTY_TELL_URL port must be between 1 and 65535")
    return parsed.hostname, port, value


def launcher_environment(*, tell_host: str, tell_port: int, tell_url: str) -> dict[str, str]:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    return {
        "LLM_TTY_TELL_HOST": tell_host,
        "LLM_TTY_TELL_PORT": str(tell_port),
        "LLM_TTY_TELL_URL": tell_url,
        "SHELL": default_shell,
    }


def default_launcher_command(project_root: Path) -> str:
    return shlex.quote(str(project_root / "bin" / "start-local.sh"))


def describe_launcher(command: str, tell_host: str, tell_port: int, tell_url: str) -> EnvironmentSpec:
    shell = os.environ.get("SHELL", "/bin/bash")
    env = os.environ.copy()
    env.update(launcher_environment(tell_host=tell_host, tell_port=tell_port, tell_url=tell_url))
    env["LLM_TTY_LAUNCHER_MODE"] = "describe"
    result = subprocess.run(
        [shell, "-lc", command],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"launcher describe output must be valid JSON: {result.stdout!r}") from exc
    required_fields = {"display_name", "prompt_text", "interactive_startup", "tell_server_host"}
    missing = required_fields.difference(payload)
    if missing:
        raise RuntimeError(f"launcher describe output missing fields: {sorted(missing)}")
    return EnvironmentSpec(
        command=[shell, "-lc", command],
        env=launcher_environment(tell_host=tell_host, tell_port=tell_port, tell_url=tell_url),
        display_name=str(payload["display_name"]),
        prompt_text=str(payload["prompt_text"]),
        interactive_startup=bool(payload["interactive_startup"]),
        tell_server_host=str(payload["tell_server_host"]),
        ready_command=(None if payload.get("ready_command") in {None, ""} else str(payload["ready_command"])),
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="llm-tty",
        usage="llm-tty [options] [prompt]",
        description="llm-tty - starts an interactive session by default",
    )
    parser.add_argument("--launcher", help="Startup command/script that creates the execution environment.")
    parser.add_argument("--system-file", help="Override the system prompt file path.")
    parser.add_argument("--compact-file", help="Override the compact prompt file path.")
    parser.add_argument(
        "--suppress-print-tell-message",
        action="append",
        default=[],
        help="In print mode, do not echo tell messages that exactly match this value.",
    )
    parser.add_argument("-p", "--print", action="store_true", dest="print_mode", help="Print tty output and exit when the session ends or tell is triggered.")
    parser.add_argument("prompt", nargs="?", default="", help="Your prompt")
    args = parser.parse_args()
    
    project_root = Path(__file__).resolve().parent.parent
    session_id = generate_session_id()
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()
    tell_host, tell_port, tell_url = parse_tell_endpoint()
    launcher_command = args.launcher.strip() if args.launcher else default_launcher_command(project_root)
    environment = describe_launcher(launcher_command, tell_host, tell_port, tell_url)
    control_socket_path = str(session_store.session_dir / "pty-control.sock")
    runtime = create_session_runtime(
        environment=environment,
        project_root=project_root,
        session_store=session_store,
        control_socket_path=control_socket_path,
        system_prompt_path=(Path(args.system_file).resolve() if args.system_file else None),
        compact_prompt_path=(Path(args.compact_file).resolve() if args.compact_file else None),
    )
    control_client = TurnControlClient(control_socket_path)
    stop_on_tell = threading.Event()
    tell_server = TellServer(
        hub=tell_hub,
        port=tell_port,
        host=environment.tell_server_host,
        control_client=control_client,
        request_reply=(
            _print_mode_tell_handler(
                stop_on_tell,
                runtime,
                suppress_messages={value for value in args.suppress_print_tell_message if value},
            )
            if args.print_mode
            else None
        ),
    )
    tell_server.start()

    try:
        if not args.print_mode:
            os.write(sys.stdout.fileno(), stream_boundary("begin", session_id))
        if (startup_exit_code := runtime.complete_startup()) is not None:
            return startup_exit_code

        result = ResultHolder()

        def worker() -> None:
            try:
                result.exit_code = runtime.run(args.prompt)
            except BaseException as exc:
                result.error = exc
                session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()

        if args.print_mode:
            _run_print_loop(
                event_queue=session_store.event_queue,
                runtime=runtime,
                thread=thread,
                result=result,
                stop_on_tell=stop_on_tell,
            )
        else:
            ui = TUI(session_id=session_id, event_queue=session_store.event_queue, tell_hub=tell_hub)
            if not ui.run():
                ui.stop()
                return 130
            thread.join()

        if result.error:
            raise result.error
        return 0 if args.print_mode and stop_on_tell.is_set() else result.exit_code
    finally:
        runtime.close()
        tell_server.close()
        if not args.print_mode:
            os.write(sys.stdout.fileno(), stream_boundary("end", session_id))


def stream_boundary(kind: str, session_id: str) -> bytes:
    label = "llm-tty begin" if kind == "begin" else "llm-tty end"
    prefix = "" if kind == "begin" else "\n"
    return f"{prefix}----- {label}: {session_id} -----\n".encode("utf-8")


def _run_print_loop(
    *,
    event_queue,
    runtime,
    thread: threading.Thread,
    result: ResultHolder,
    stop_on_tell: threading.Event,
) -> None:
    stdout_fd = sys.stdout.fileno()
    while thread.is_alive():
        _drain_print_events(stdout_fd, event_queue)
        if stop_on_tell.is_set():
            runtime.request_stop(0)
        thread.join(timeout=0.05)
    _drain_print_events(stdout_fd, event_queue)


def _drain_print_events(stdout_fd: int, event_queue) -> None:
    while True:
        try:
            event = event_queue.get_nowait()
        except Empty:
            return
        event_type = str(event.get("type", ""))
        data = event.get("data", {})
        if not isinstance(data, dict):
            continue
        if event_type == "tty.output":
            if text := str(data.get("raw_text") or ""):
                if _should_print_raw_output(text):
                    os.write(stdout_fd, text.encode("utf-8"))
        elif event_type == "runtime.error":
            if text := str(data.get("text") or "").strip():
                os.write(stdout_fd, f"\n[llm-tty] runtime error: {text}\n".encode("utf-8"))


def _print_mode_tell_handler(stop_on_tell: threading.Event, runtime, suppress_messages: set[str] | None = None):
    stdout_fd = sys.stdout.fileno()
    suppressed = suppress_messages or set()

    def handle(message: str) -> str:
        if message not in suppressed:
            payload = message if message.endswith("\n") else f"{message}\n"
            os.write(stdout_fd, payload.encode("utf-8"))
        stop_on_tell.set()
        runtime.request_stop(0)
        return ""

    return handle


def _should_print_raw_output(raw_text: str) -> bool:
    normalized = _normalize_terminal_text(raw_text)
    if not normalized.strip():
        return False
    stripped = normalized.strip("\n")
    if "\n" not in stripped and PRINT_PROMPT_DETECTOR.detect(stripped) == stripped:
        return False
    return True


def _normalize_terminal_text(text: str) -> str:
    normalized = text.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    return ANSI_CSI_RE.sub("", ANSI_OSC_RE.sub("", normalized))


def _friendly_error_message(exc: BaseException) -> str:
    if isinstance(exc, subprocess.CalledProcessError):
        detail = (exc.stderr or exc.stdout or "").strip()
        return "launcher describe failed" if not detail else f"launcher describe failed: {detail}"

    message = str(exc)
    if message == "LLM_TTY_TELL_URL is required":
        return "配置缺失: 请设置 LLM_TTY_TELL_URL，例如 `export LLM_TTY_TELL_URL=http://127.0.0.1:9595`。"
    if message.startswith("LLM_TTY_TELL_URL must be a full URL"):
        return "配置错误: LLM_TTY_TELL_URL 必须是完整 URL，例如 `http://127.0.0.1:9595`。"
    if "LLM_TTY_TELL_URL must include" in message:
        return "配置错误: LLM_TTY_TELL_URL 必须显式包含端口，例如 `http://127.0.0.1:9595`。"
    if message.startswith("LLM_TTY_TELL_URL port must be"):
        return "配置错误: LLM_TTY_TELL_URL 的端口必须在 1-65535 之间。"
    if message == "LLM_API_KEY is required":
        return "配置缺失: 请设置 LLM_API_KEY。"
    if message == "LLM_MODEL is required":
        return "配置缺失: 请设置 LLM_MODEL。"
    return message


def cli_main() -> int:
    try:
        return main()
    except KeyboardInterrupt:
        return 130
    except (RuntimeError, LLMError, subprocess.CalledProcessError) as exc:
        print(_friendly_error_message(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(cli_main())
