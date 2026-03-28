from __future__ import annotations

import time

from .context import ContextManager
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore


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
    startup_output = startup_frame.text.strip()
    if startup_output:
        ui.post_message("shell", startup_output)
        context.append_user_text(startup_output)

    try:
        while True:
            if prompt.strip():
                answer = prompt.strip()
                prompt = ""
                ui.post_message("user", answer)
            else:
                ui.post("status", "waiting-user")
                ui.post("activity", "user")
                answer = ui.wait_for_user_turn("请输入任务或下一步指令。")
                ui.post_message("user", answer)
            if answer.strip() == "/exit":
                ui.post("status", "stopped")
                return 0
            context.append_user_text(answer)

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
                if not reply.strip():
                    reply = 'tell "我没有得到可执行的下一步指令。请继续说明你希望我做什么。"'
                stripped_reply = reply.strip()
                if stripped_reply.startswith('tell "') and stripped_reply.endswith('"'):
                    tell_message = stripped_reply[6:-1]
                    context.append_assistant_text(reply)
                    ui.post_message("assistant", reply)
                    ui.post("activity", "user")
                    answer = ui.wait_for_user_turn(tell_message)
                    ui.post_message("user", answer)
                    if answer.strip() == "/exit":
                        ui.post("status", "stopped")
                        return 0
                    context.append_user_text(answer)
                    continue

                context.append_assistant_text(reply)
                ui.post_message("assistant", reply)
                bridge.send_text(reply)
                ui.post("activity", "bash")
                shell_output, exit_code = collect_shell_output(
                    bridge,
                    [line for line in reply.strip().splitlines() if line.strip()],
                )
                if exit_code is not None:
                    ui.post("status", f"done exit={exit_code}")
                    return exit_code
                if shell_output.strip():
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
) -> tuple[str, int | None]:
    chunks: list[str] = []
    deadline = time.monotonic() + bridge.max_frame_ms / 1000
    while True:
        frame = bridge.read_frame()
        visible_text = frame.text
        visible_text, pending_echo_lines = strip_echoed_input(visible_text, pending_echo_lines)
        if visible_text:
            chunks.append(visible_text)
        if frame.reason == "eof":
            return "\n".join(part for part in chunks if part.strip()), bridge.wait()
        if frame.reason == "idle":
            if time.monotonic() < deadline:
                continue
            return "\n".join(part for part in chunks if part.strip()), None
