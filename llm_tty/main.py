from __future__ import annotations

import argparse
import threading
from pathlib import Path

from .prompt_loader import load_prompt_file
from .runtime import run_session
from .session_store import SessionStore, generate_session_id
from .tui import TUI


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="llm-tty",
        usage="llm-tty [options] [prompt]",
        description="llm-tty - starts an interactive session by default",
    )
    parser.add_argument("prompt", nargs="?", help="Your prompt")
    parser.add_argument(
        "-r",
        "--resume",
        help="Resume a conversation by session ID",
    )
    args = parser.parse_args()
    return args


def main() -> int:
    args = parse_args()
    project_root = Path(__file__).resolve().parent.parent
    system_prompt = load_prompt_file(project_root / "SYSTEM.md")
    compact_prompt = load_prompt_file(project_root / "COMPACT.md")

    resume_session_id = resolve_resume_session_id(project_root / "session", args.resume)
    session_id = resume_session_id or generate_session_id()
    session_store = SessionStore(project_root / "session", session_id)

    ui = TUI(session_id=session_id)
    holder: dict[str, int] = {"exit_code": 1}
    error_holder: dict[str, BaseException] = {}

    def worker() -> None:
        try:
            ui.post("status", "starting")
            result = run_session(
                prompt=args.prompt or "",
                project_root=project_root,
                ui=ui,
                session_store=session_store,
                system_prompt=system_prompt,
                compact_prompt=compact_prompt,
                resume=bool(resume_session_id),
            )
            holder["exit_code"] = result.exit_code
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


def resolve_resume_session_id(session_root: Path, resume_value: str | None) -> str | None:
    if not resume_value:
        return None
    session_path = session_root / resume_value / "trajectory" / "context.jsonl"
    if not session_path.exists():
        raise RuntimeError(f"resume session not found: {resume_value}")
    return resume_value


if __name__ == "__main__":
    raise SystemExit(main())
