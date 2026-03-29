from __future__ import annotations

import time
from pathlib import Path

from .context import ContextManager
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .shell_layer import apply_shell_layer, consume_shell_frame, resolve_target
from .tell_server import TellServer


def run_session(
    prompt: str,
    command: str | None,
    project_root: Path,
    ui: object,
    session_store: SessionStore,
) -> int:
    target = apply_shell_layer(resolve_target(command))
    session_store.append_event("session.started", {"command": target.command})
    system_prompt = read_text(project_root / "SYSTEM.md")
    compact_prompt = read_text(project_root / "COMPACT.md")
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda messages: client.summarize(messages, compact_prompt),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
        persist_initial_messages=True,
    )
    tell_server = TellServer(ask_user=lambda message: ask_user(ui, session_store, message))
    tell_server.start()
    tell_url = f"127.0.0.1:{tell_server.port}"
    initial_tell = f'curl -X POST {tell_url} -d "tell=已就绪，请下达任务。"'
    target.env["LLM_TTY_TELL_URL"] = tell_url
    bridge = PTYBridge(
        command=target.command,
        env=target.env,
        event_writer=session_store.append_event,
    )
    bridge.start()
    ui.post("status", "running")
    ui.post("activity", "tty")
    startup = bridge.read_frame().text
    current_prompt = target.shell.detect_prompt(startup) if target.shell else ""
    context.append_assistant_text(initial_tell)
    session_store.append_event("assistant.output", {"text": initial_tell})
    ui.post_message("assistant", initial_tell)
    answer = prompt.strip() or wait_for_initial_input(ui, session_store)

    try:
        ui.post_message("user", answer)
        session_store.append_event("user.input", {"text": answer})
        if answer.strip() == "/exit":
            ui.post("status", "stopped")
            session_store.append_event("session.ended", {"exit_code": 0})
            return 0
        context.append_user_text(f"{answer}\n{current_prompt}" if current_prompt else answer)

        while True:
            try:
                reply = complete(client, context, ui)
            except RuntimeError as exc:
                ui.post_message("error", str(exc))
                ui.post("status", "failed")
                session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})
                return 1
            context.append_assistant_text(reply)
            session_store.append_event("assistant.output", {"text": reply})
            ui.post_message("assistant", reply)
            control = control_bytes(reply)
            if control is not None:
                bridge.send_bytes(control)
                pending_echo: list[str] = []
                wait_for_prompt = True
            else:
                session_store.append_tty_bytes(render_tty_input(reply))
                bridge.send_text(reply)
                pending_echo = [line for line in reply.strip().splitlines() if line.strip()]
                wait_for_prompt = False
            ui.post("activity", "tty")
            shell_output, current_prompt, exit_code = read_turn(
                bridge,
                pending_echo,
                current_prompt,
                target.shell,
                wait_for_prompt,
            )
            if shell_output:
                ui.post_message("shell", shell_output)
                context.append_user_text(shell_output)
            if exit_code is not None:
                ui.post("status", f"done exit={exit_code}")
                session_store.append_event("session.ended", {"exit_code": exit_code})
                return exit_code
    finally:
        bridge.terminate()
        bridge.close()
        tell_server.close()


def complete(client: LLMClient, context: ContextManager, ui: object) -> str:
    ui.post("status", "running")
    ui.post("activity", "llm")
    context.compact_if_needed()
    last_error: Exception | None = None
    for _ in range(3):
        try:
            reply = client.complete(context.build_messages()).strip()
            if reply:
                return reply
            last_error = RuntimeError("LLM returned an empty reply")
            time.sleep(1)
        except LLMError as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"LLM request failed after retries: {last_error}")


def read_turn(
    bridge: PTYBridge,
    pending_echo: list[str],
    current_prompt: str,
    shell: object | None,
    wait_for_prompt: bool = False,
) -> tuple[str, str, int | None]:
    chunks: list[str] = []

    while True:
        frame = bridge.read_frame()
        text = frame.text
        prompt = ""
        if shell is not None:
            text, prompt = consume_shell_frame(shell, frame, pending_echo)
            current_prompt = prompt or current_prompt
        if text:
            chunks.append(text)
            if shell is not None and prompt:
                break
        if frame.reason == "eof":
            return "\n".join(part for part in chunks if part.strip()), current_prompt, bridge.wait()
        if frame.reason == "idle":
            if shell is not None and not prompt:
                if wait_for_prompt:
                    continue
                if not any(part.strip() for part in chunks):
                    continue
            break
    return "\n".join(part for part in chunks if part.strip()), current_prompt, None


def wait_for_initial_input(ui: object, session_store: SessionStore) -> str:
    session_store.append_event("control.ask_user", {"text": "已就绪，请下达任务。"})
    ui.post("status", "waiting-user")
    ui.post("activity", "user")
    answer = ui.wait_for_user_turn("已就绪，请下达任务。")
    session_store.append_event("control.user_reply", {"text": answer})
    return answer


def ask_user(ui: object, session_store: SessionStore, message: str) -> str:
    session_store.append_event("control.ask_user", {"text": message})
    ui.post("status", "waiting-user")
    ui.post("activity", "user")
    answer = ui.wait_for_user_turn(message)
    session_store.append_event("user.input", {"text": answer})
    session_store.append_event("control.user_reply", {"text": answer})
    return answer


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def control_bytes(reply: str) -> bytes | None:
    normalized = reply.strip().upper().replace(" ", "").replace("-", "")
    if normalized in {"CTRLC", "^C"}:
        return b"\x03"
    if normalized in {"CTRLD", "^D"}:
        return b"\x04"
    if normalized in {"CTRLZ", "^Z"}:
        return b"\x1a"
    return None


def render_tty_input(text: str) -> bytes:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return b""
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")
