from __future__ import annotations

import re
import time

from .context import ContextManager
from .frame import ControlEvent
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore


SHELL_PROMPT_RE = re.compile(r"^[^\n]*[A-Za-z0-9_.@:/~-][#$%>] ?$")
PYTHON_PROMPT_RE = re.compile(r"^(>>>|\.\.\.) ?$")
NODE_PROMPT_RE = re.compile(r"^> ?$")
SQLITE_PROMPT_RE = re.compile(r"^sqlite> ?$")
MYSQL_PROMPT_RE = re.compile(r"^(mysql|mariadb)> ?$")
POSTGRES_PROMPT_RE = re.compile(r"^[A-Za-z0-9_:-]+[=#-]> ?$")
IRB_PROMPT_RE = re.compile(r"^irb\(.+\):\d+:\d+> ?$")
GDB_PROMPT_RE = re.compile(r"^\(gdb\) ?$")


def run_session(
    prompt: str,
    ui: object,
    session_store: SessionStore,
    system_prompt: str,
    compact_prompt: str,
) -> int:
    client = LLMClient()
    initial_messages = [{"role": "system", "content": system_prompt}]
    context = ContextManager(
        summarize_fn=lambda messages: client.summarize(messages, compact_prompt),
        session_store=session_store,
        initial_messages=initial_messages,
        persist_initial_messages=True,
    )
    bridge = PTYBridge()
    bridge.start()
    ui.post("status", "running")
    ui.post("activity", "bash")
    startup_frame = bridge.read_frame()
    startup_lines = [line for line in startup_frame.text.splitlines() if line.strip()]
    current_prompt = startup_lines[-1] if startup_lines else ""
    seeded = 'tell "已就绪，请下达任务。"'
    context.append_assistant_text(seeded)
    ui.post_message("assistant", seeded)
    ui.post_message("shell", render_tell_output("已就绪，请下达任务。", current_prompt))
    pending_user_prompt = "已就绪，请下达任务。"
    queued_user_input = prompt.strip() if prompt.strip() else None

    try:
        while True:
            if queued_user_input is not None:
                answer = queued_user_input
                queued_user_input = None
                ui.post_message("user", answer)
            else:
                ui.post("status", "waiting-user")
                ui.post("activity", "user")
                answer = ui.wait_for_user_turn(pending_user_prompt)
                ui.post_message("user", answer)
            if answer.strip() == "/exit":
                ui.post("status", "stopped")
                return 0
            context.append_user_text(f"{answer}\n{current_prompt}" if current_prompt else answer)

            while True:
                ui.post("status", "running")
                ui.post("activity", "llm")
                context.compact_if_needed()
                last_error: Exception | None = None
                for _ in range(3):
                    try:
                        reply = client.complete(context.build_messages())
                        break
                    except LLMError as exc:
                        last_error = exc
                        time.sleep(1)
                else:
                    raise RuntimeError(f"LLM request failed after retries: {last_error}")

                context.append_assistant_text(reply)
                ui.post_message("assistant", reply)
                bridge.send_text(reply)
                ui.post("activity", "bash")
                shell_output, current_prompt, exit_code, control_events = collect_shell_output(
                    bridge,
                    [line for line in reply.strip().splitlines() if line.strip()],
                )
                if exit_code is not None:
                    ui.post("status", f"done exit={exit_code}")
                    return exit_code
                tell_event = first_control_event(control_events, "tell")
                if tell_event is not None:
                    ui.post_message("shell", render_tell_output(tell_event.message, current_prompt))
                    pending_user_prompt = tell_event.message
                    break
                if not shell_output.strip() and current_prompt:
                    shell_output = current_prompt
                ui.post_message("shell", shell_output)
                context.append_user_text(shell_output)
                continue
    finally:
        bridge.terminate()
        bridge.close()


def strip_echoed_input(text: str, pending_echo_lines: list[str]) -> tuple[str, list[str]]:
    if not text.strip() or not pending_echo_lines:
        return text, pending_echo_lines
    text_lines = text.splitlines()
    remaining_pending = list(pending_echo_lines)
    index = 0
    matched_any = False

    while index < len(text_lines) and remaining_pending:
        current = text_lines[index]
        expected = remaining_pending[0]
        if current == expected:
            matched_any = True
            remaining_pending.pop(0)
            index += 1
            while index < len(text_lines) and not text_lines[index].strip():
                index += 1
            continue
        break

    if not matched_any:
        return text, pending_echo_lines

    return "\n".join(text_lines[index:]), remaining_pending


def collect_shell_output(
    bridge: PTYBridge,
    pending_echo_lines: list[str],
) -> tuple[str, str, int | None, list[ControlEvent]]:
    chunks: list[str] = []
    control_events: list[ControlEvent] = []
    current_prompt = ""
    while True:
        frame = bridge.read_frame()
        control_events.extend(frame.control_events)
        visible_text = frame.text
        visible_text, pending_echo_lines = strip_echoed_input(visible_text, pending_echo_lines)
        if visible_text:
            chunks.append(visible_text)
            visible_lines = [line for line in visible_text.splitlines() if line.strip()]
            prompt_candidate = visible_lines[-1] if visible_lines else ""
            if prompt_candidate:
                current_prompt = prompt_candidate
                if looks_like_prompt(prompt_candidate):
                    return "\n".join(part for part in chunks if part.strip()), current_prompt, None, control_events
        if frame.reason == "eof":
            return "\n".join(part for part in chunks if part.strip()), current_prompt, bridge.wait(), control_events
        if frame.reason == "idle":
            return "\n".join(part for part in chunks if part.strip()), current_prompt, None, control_events


def render_tell_output(message: str, prompt_line: str) -> str:
    parts = [part for part in [message, prompt_line] if part]
    return "\n".join(parts)


def first_control_event(events: list[ControlEvent], kind: str) -> ControlEvent | None:
    for event in events:
        if event.kind == kind:
            return event
    return None


def looks_like_prompt(line: str) -> bool:
    stripped = line.rstrip()
    if not stripped:
        return False
    patterns = (
        PYTHON_PROMPT_RE,
        NODE_PROMPT_RE,
        SQLITE_PROMPT_RE,
        MYSQL_PROMPT_RE,
        POSTGRES_PROMPT_RE,
        IRB_PROMPT_RE,
        GDB_PROMPT_RE,
        SHELL_PROMPT_RE,
    )
    return any(pattern.match(stripped) for pattern in patterns)
