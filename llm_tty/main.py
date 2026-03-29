from __future__ import annotations

import argparse
import threading
from pathlib import Path

from .runtime import run_session
from .session_store import SessionStore, generate_session_id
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

    ui = TUI(session_id=session_id, tty_log_path=session_store.tty_log_path)
    holder: dict[str, int] = {"exit_code": 1}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            ui.post("status", "starting")
            holder["exit_code"] = run_session(
                prompt=args.prompt or "",
                command=args.command,
                project_root=project_root,
                ui=ui,
                session_store=session_store,
            )
        except BaseException as exc:
            error_holder["error"] = exc
            ui.post_message("error", f"fatal: {exc}")
            ui.post("status", "failed")
        finally:
            ui.stop()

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
