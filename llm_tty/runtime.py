from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import time

from .context import ContextManager
from .frame import parse_control_lines
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore


@dataclass
class SessionResult:
    session_id: str
    exit_code: int


class NullUI:
    def post(self, kind: str, payload: str = "") -> None:
        return None

    def post_message(self, role: str, payload: str) -> None:
        if role in {"assistant", "shell", "user", "status", "error"}:
            print(payload)

    def wait_for_user_turn(self, prompt: str) -> str:
        return input(f"{prompt}\n> ")


def run_session(
    prompt: str,
    project_root: Path,
    ui: object,
    session_store: SessionStore,
    system_prompt: str,
    compact_prompt: str,
    resume: bool = False,
) -> SessionResult:
    client = LLMClient()
    initial_messages = (
        session_store.load_messages()
        if resume
        else [{"role": "system", "content": system_prompt}]
    )
    context = ContextManager(
        summarize_fn=lambda messages: client.summarize(messages, compact_prompt),
        session_store=session_store,
        initial_messages=initial_messages,
        persist_initial_messages=not resume,
    )
    bridge = PTYBridge(bin_dir=str(project_root / "bin"))
    bridge.start()
    ui.post("status", "running")
    ui.post("activity", "bash")
    startup_frame = bridge.read_frame()
    _, startup_visible = parse_control_lines(startup_frame.text)
    current_prompt = extract_prompt_line(startup_visible)

    if resume:
        ui.post_message("status", "Resumed conversation in a fresh shell session.")
        render_history(ui, initial_messages)
        pending_user_prompt = extract_last_tell_message(initial_messages) or "Continue the conversation"
    else:
        seeded = 'tell "已就绪，请下达任务。"'
        context.append_assistant_text(seeded)
        ui.post_message("assistant", seeded)
        ui.post_message("shell", format_tell_shell_output(seeded, current_prompt))
        pending_user_prompt = "已就绪，请下达任务。"
    queued_user_input = prompt.strip() if prompt.strip() and not resume else None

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
                return SessionResult(session_id=session_store.session_id, exit_code=0)
            context.append_human_text(join_user_and_prompt(answer, current_prompt))

            while True:
                ui.post("status", "running")
                ui.post("activity", "llm")
                context.compact_if_needed()
                reply = complete_with_retry(client, context.build_messages())
                if not reply.strip():
                    reply = 'tell "我没有得到可执行的下一步指令。请继续说明你希望我做什么。"'
                if is_tell_message(reply):
                    context.append_assistant_text(reply)
                    ui.post_message("assistant", reply)
                    ui.post_message("shell", format_tell_shell_output(reply, current_prompt))
                    pending_user_prompt = extract_tell_message(reply) or "Continue"
                    break

                context.append_assistant_text(reply)
                ui.post_message("assistant", reply)
                bridge.send_text(reply)
                ui.post("activity", "bash")
                shell_output, current_prompt, exit_code = collect_shell_output(
                    bridge,
                    build_pending_echo_lines(reply),
                )
                if exit_code is not None:
                    ui.post("status", f"done exit={exit_code}")
                    return SessionResult(session_id=session_store.session_id, exit_code=exit_code)
                if not shell_output.strip() and current_prompt:
                    shell_output = current_prompt
                ui.post_message("shell", shell_output)
                context.append_tty_output(shell_output)
                continue
    finally:
        bridge.terminate()
        bridge.close()


def complete_with_retry(client: LLMClient, messages: list[dict[str, str]]) -> str:
    last_error: Exception | None = None
    for _ in range(3):
        try:
            return client.complete(messages)
        except LLMError as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"LLM request failed after retries: {last_error}")


def build_pending_echo_lines(text: str) -> list[str]:
    return [line for line in text.strip().splitlines() if line.strip()]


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


def extract_last_tell_message(messages: list[dict[str, str]]) -> str | None:
    for message in reversed(messages):
        if message.get("role") != "assistant":
            continue
        content = message.get("content", "").strip()
        if is_tell_message(content):
            return extract_tell_message(content)
    return None


def render_history(ui: object, messages: list[dict[str, str]]) -> None:
    waiting_for_human = False
    seen_assistant = False
    for message in messages:
        content = message.get("content", "")
        if not content.strip() or message.get("role") == "system":
            continue
        if message.get("role") == "assistant":
            ui.post_message("assistant", content)
            seen_assistant = True
            waiting_for_human = is_tell_message(content)
            continue
        if not seen_assistant or waiting_for_human:
            ui.post_message("user", display_user_content(content))
            waiting_for_human = False
        else:
            ui.post_message("shell", content)


def is_tell_message(content: str) -> bool:
    content = content.strip()
    return content.startswith('tell "') and content.endswith('"')


def extract_tell_message(content: str) -> str | None:
    if not is_tell_message(content):
        return None
    return content.strip()[6:-1]


def format_tell_shell_output(reply: str, prompt_line: str) -> str:
    message = extract_tell_message(reply) or ""
    parts = [part for part in [message, prompt_line] if part]
    return "\n".join(parts)


def join_user_and_prompt(user_text: str, prompt_line: str) -> str:
    return f"{user_text}\n{prompt_line}" if prompt_line else user_text


def display_user_content(content: str) -> str:
    lines = content.splitlines()
    if len(lines) >= 2 and is_prompt_like(lines[-1]):
        return "\n".join(lines[:-1]).strip()
    return content


def extract_prompt_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""


def is_prompt_like(line: str) -> bool:
    stripped = line.strip()
    return (
        stripped.endswith("$")
        or stripped.endswith("#")
        or stripped.endswith("%")
        or stripped.endswith("$ ")
        or stripped.endswith("# ")
        or stripped.endswith("% ")
    )


def collect_shell_output(
    bridge: PTYBridge,
    pending_echo_lines: list[str],
) -> tuple[str, str, int | None]:
    chunks: list[str] = []
    current_prompt = bridge.prompt
    deadline = time.monotonic() + bridge.max_frame_ms / 1000
    while True:
        frame = bridge.read_frame()
        controls, visible_text = parse_control_lines(frame.text)
        visible_text, pending_echo_lines = strip_echoed_input(visible_text, pending_echo_lines)
        if visible_text:
            chunks.append(visible_text)
            prompt_candidate = extract_prompt_line(visible_text)
            if prompt_candidate:
                current_prompt = prompt_candidate
        if frame.reason == "eof":
            return "\n".join(part for part in chunks if part.strip()), current_prompt, bridge.wait()
        if frame.reason == "prompt":
            return "\n".join(part for part in chunks if part.strip()), current_prompt, None
        if frame.reason == "idle":
            if time.monotonic() < deadline:
                continue
            return "\n".join(part for part in chunks if part.strip()), current_prompt, None
