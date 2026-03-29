from __future__ import annotations

import argparse
import threading
from pathlib import Path

from .runtime import run_session
from .session_store import SessionStore, generate_session_id
from .tell_server import TellHub
from .tui import TUI


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="llm-tty",
        usage="llm-tty [options] [prompt]",
        description="llm-tty - starts an interactive session by default",
    )
    parser.add_argument("--command", help="Program to run inside the tty")
    parser.add_argument("prompt", nargs="?", help="Your prompt")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_root = Path(__file__).resolve().parent.parent
    session_id = generate_session_id()
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()

    ui = TUI(session_id=session_id, events_path=session_store.events_path, tell_hub=tell_hub)
    initial_prompt = args.prompt or ""
    try:
        if not initial_prompt.strip():
            initial_prompt = ui.read_initial_prompt()
    except KeyboardInterrupt:
        return 130
    holder: dict[str, int] = {"exit_code": 1}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            holder["exit_code"] = run_session(
                prompt=initial_prompt,
                command=args.command,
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
