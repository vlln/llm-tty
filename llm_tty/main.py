from __future__ import annotations

import argparse
import subprocess
import threading
import tempfile
from pathlib import Path

from .environment import format_ssh_command_template
from .runtime import run_session
from .session_store import SessionStore, generate_session_id
from .tell_server import TellHub
from .tui import TUI


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="llm-tty",
        usage="llm-tty [options] [prompt]",
        description="llm-tty - starts an interactive session by default",
    )
    parser.add_argument("--env", choices=["local", "docker", "ssh"], default="local", help="Execution environment")
    parser.add_argument("--program", help="Foreground program to run inside the selected environment")
    parser.add_argument("--bootstrap", help="Bootstrap shell snippet to run before the foreground program starts")
    parser.add_argument("--cwd", help="Working directory inside the selected environment")
    parser.add_argument("--docker-container", help="Container name/id used when --env docker")
    parser.add_argument("--docker-tell-host", help="Host name/IP reachable from docker container back to llm-tty tell server")
    parser.add_argument("--ssh-host", help="SSH host used when --env ssh")
    parser.add_argument("--ssh-launcher", help="Custom SSH launcher command template. Available placeholders: {host} {remote_command} {local_tell_port} {remote_tell_port}")
    parser.add_argument("--ssh-prepare", help="Interactive SSH prepare command template run before llm-tty starts. Available placeholders: {host} {control_path}")
    parser.add_argument("--ssh-control-path", help="SSH ControlPath shared by --ssh-prepare and the session launcher")
    parser.add_argument("prompt", nargs="?", help="Your prompt")
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parent.parent
    session_id = generate_session_id()
    ssh_control_path = args.ssh_control_path or str(Path(tempfile.gettempdir()) / f"llm-tty-ssh-{session_id}.sock")
    if args.env == "ssh" and args.ssh_prepare:
        run_ssh_prepare(
            host=args.ssh_host,
            template=args.ssh_prepare,
            control_path=ssh_control_path,
        )
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()

    ui = TUI(session_id=session_id, event_queue=session_store.event_queue, tell_hub=tell_hub)
    holder: dict[str, int] = {"exit_code": 1}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            holder["exit_code"] = run_session(
                prompt=args.prompt or "",
                env_name=args.env,
                program=args.program,
                bootstrap=args.bootstrap,
                cwd=args.cwd,
                docker_container=args.docker_container,
                docker_tell_host=args.docker_tell_host,
                ssh_host=args.ssh_host,
                ssh_launcher=args.ssh_launcher,
                ssh_control_path=ssh_control_path if args.env == "ssh" else None,
                project_root=project_root,
                tell_hub=tell_hub,
                session_store=session_store,
            )
        except BaseException as exc:
            error_holder["error"] = exc
            session_store.append_event("runtime.error", {"text": f"fatal: {exc}"})
            session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    completed = ui.run()
    if not completed:
        ui.stop()
        return 130
    thread.join()
    if "error" in error_holder:
        raise error_holder["error"]
    return holder["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())


def run_ssh_prepare(host: str | None, template: str, control_path: str) -> None:
    if not host:
        raise ValueError("--ssh-host is required when --ssh-prepare is used")
    command = format_ssh_command_template(
        template,
        host=host,
        remote_command="",
        local_tell_port=0,
        remote_tell_port=0,
        control_path=control_path,
    )
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"ssh prepare failed with exit code {result.returncode}")
