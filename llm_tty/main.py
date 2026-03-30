from __future__ import annotations

import argparse
import shlex
import threading
from dataclasses import dataclass
from pathlib import Path

from .runtime import create_session_runtime
from .session_store import SessionStore, generate_session_id
from .tell_server import TellHub
from .tui import TUI


@dataclass
class ResultHolder:
    exit_code: int = 1
    error: BaseException | None = None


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
    launcher = (args.launcher or "").strip()
    if launcher:
        display_name = "launcher"
        interactive_startup = True
    else:
        launcher = shlex.quote(str(project_root / "bin" / "start-local.sh"))
        display_name = "local"
        interactive_startup = False

    session_id = generate_session_id()
    session_store = SessionStore(project_root / "session", session_id)
    tell_hub = TellHub()
    
    runtime = create_session_runtime(
        launcher=launcher,
        display_name=display_name,
        interactive_startup=interactive_startup,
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
