from __future__ import annotations

import argparse
import os
import shlex
import threading
from dataclasses import dataclass
from pathlib import Path

from .environment import EnvironmentSpec
from .runtime import create_session_runtime
from .session_store import SessionStore, generate_session_id
from .tell_server import TellHub, TellServer
from .tui import TUI


@dataclass
class ResultHolder:
    exit_code: int = 1
    error: BaseException | None = None


DEFAULT_ENVIRONMENT_PROMPT = (
    "当前执行环境由启动脚本建立。llm-tty 核心只提供一条稳定的带外信道坐标："
    "LLM_TTY_TELL_HOST 与 LLM_TTY_TELL_PORT。\n"
    "如果你需要交还控制权、确认目标或等待人类回复，请使用当前环境原生提供的方式触发这条信道。"
    "具体命令、协议、阻塞语义与返回内容都由该环境自行定义，而不是由 llm-tty 核心规定。"
)
DEFAULT_STARTUP_TELL_COMMAND = 'curl -X POST "$LLM_TTY_TELL_URL" -d "tell=请提供当前任务或下一步目标"'


def read_configured_tell_port() -> int:
    value = os.environ.get("LLM_TTY_TELL_PORT", "").strip()
    if not value:
        raise RuntimeError("LLM_TTY_TELL_PORT is required")
    try:
        port = int(value)
    except ValueError as exc:
        raise RuntimeError("LLM_TTY_TELL_PORT must be an integer") from exc
    if not (0 < port < 65536):
        raise RuntimeError("LLM_TTY_TELL_PORT must be between 1 and 65535")
    return port


def read_configured_tell_url() -> str:
    value = os.environ.get("LLM_TTY_TELL_URL", "").strip()
    if not value:
        raise RuntimeError("LLM_TTY_TELL_URL is required")
    return value


def _base_environment(*, launcher: str, display_name: str, interactive_startup: bool, tell_port: int) -> EnvironmentSpec:
    default_shell = os.environ.get("SHELL", "/bin/bash")
    return EnvironmentSpec(
        command=[default_shell, "-lc", launcher],
        env={
            "LLM_TTY_TELL_HOST": "127.0.0.1",
            "LLM_TTY_TELL_PORT": str(tell_port),
            "LLM_TTY_TELL_URL": read_configured_tell_url(),
        },
        display_name=display_name,
        prompt_text=DEFAULT_ENVIRONMENT_PROMPT,
        interactive_startup=interactive_startup,
        tell_server_host="0.0.0.0" if interactive_startup else "127.0.0.1",
        ready_command=None,
    )


def build_local_shell_environment(project_root: Path, tell_port: int) -> EnvironmentSpec:
    environment = _base_environment(
        launcher=shlex.quote(str(project_root / "bin" / "start-local.sh")),
        display_name="local",
        interactive_startup=False,
        tell_port=tell_port,
    )
    environment.ready_command = DEFAULT_STARTUP_TELL_COMMAND
    return environment


def build_launcher_environment(launcher_arg: str, tell_port: int) -> EnvironmentSpec:
    return _base_environment(
        launcher=launcher_arg.strip(),
        display_name="launcher",
        interactive_startup=True,
        tell_port=tell_port,
    )


def prepare_tell_server(environment: EnvironmentSpec, tell_hub: TellHub, tell_port: int) -> TellServer:
    tell_server = TellServer(hub=tell_hub, port=tell_port)
    tell_server.start()
    if environment.tell_server_host != tell_server.host:
        tell_server.close()
        tell_server = TellServer(hub=tell_hub, port=tell_port, host=environment.tell_server_host)
        tell_server.start()
    return tell_server


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="llm-tty",
        usage="llm-tty [options] [prompt]",
        description="llm-tty - starts an interactive session by default",
    )
    parser.add_argument("--launcher", help="Startup command/script that creates the execution environment.")
    parser.add_argument("prompt", nargs="?", default="", help="Your prompt")
    args = parser.parse_args()
    
    project_root = Path(__file__).resolve().parent.parent
    session_id = generate_session_id()
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()
    tell_port = read_configured_tell_port()
    if args.launcher:
        environment = build_launcher_environment(args.launcher, tell_port)
    else:
        environment = build_local_shell_environment(project_root, tell_port)
    tell_server = prepare_tell_server(environment, tell_hub, tell_port)
    
    runtime = create_session_runtime(
        environment=environment,
        tell_server=tell_server,
        project_root=project_root,
        tell_hub=tell_hub,
        session_store=session_store,
    )
    
    try:
        if (startup_exit_code := runtime.complete_startup()) is not None:
            runtime.close()
            return startup_exit_code
    except BaseException:
        runtime.close()
        raise

    ui = TUI(session_id=session_id, event_queue=session_store.event_queue, tell_hub=tell_hub)
    result = ResultHolder()

    def worker() -> None:
        try:
            result.exit_code = runtime.run(args.prompt)
        except BaseException as exc:
            result.error = exc
            session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    
    if not ui.run():
        ui.stop()
        return 130
        
    thread.join()
    
    if result.error:
        raise result.error
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
