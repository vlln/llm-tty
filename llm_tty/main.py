from __future__ import annotations

import argparse
import subprocess
import threading
from pathlib import Path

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
    parser.add_argument("--prepare", help="Interactive prepare command run before llm-tty starts. It executes directly in the current terminal.")
    parser.add_argument("--launcher", help="Startup command/script that creates the execution environment and execs the final foreground program.")
    parser.add_argument("--program", help="Foreground program to run inside the selected environment")
    parser.add_argument("--bootstrap", help="Bootstrap shell snippet to run before the foreground program starts")
    parser.add_argument("--cwd", help="Working directory inside the selected environment")
    parser.add_argument("prompt", nargs="?", help="Your prompt")
    args = parser.parse_args()
    project_root = Path(__file__).resolve().parent.parent
    session_id = generate_session_id()
    if args.prepare:
        run_prepare(args.prepare)
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()

    ui = TUI(session_id=session_id, event_queue=session_store.event_queue, tell_hub=tell_hub)
    holder: dict[str, int] = {"exit_code": 1}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            holder["exit_code"] = run_session(
                prompt=args.prompt or "",
                launcher=args.launcher,
                program=args.program,
                bootstrap=args.bootstrap,
                cwd=args.cwd,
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


def run_prepare(command_text: str) -> None:
    result = subprocess.run(command_text, shell=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"prepare failed with exit code {result.returncode}")
