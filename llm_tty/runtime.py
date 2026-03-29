from __future__ import annotations

from dataclasses import dataclass
import time
from pathlib import Path

from .context import ContextManager
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .boundary_detectors import (
    apply_boundary_detectors,
    detect_hard_boundary,
    detect_initial_boundary,
    resolve_target,
)
from .tell_server import TellHub, TellServer


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


def run_session(
    prompt: str,
    command: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> int:
    target = apply_boundary_detectors(resolve_target(command))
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
    tell_server = TellServer(hub=tell_hub)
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
    startup = bridge.read_frame().text
    current_prompt = detect_initial_boundary(target.detector, startup)
    if prompt.strip():
        answer = prompt.strip()
    else:
        context.append_assistant_text(initial_tell)
        bridge.send_text(initial_tell)
        turn = read_turn(
            bridge,
            target.detector,
            current_prompt,
            expect_prompt=True,
        )
        current_prompt = turn.prompt
        if turn.output.strip():
            context.append_user_text(turn.output)
        if turn.exit_code is not None:
            session_store.append_event("session.ended", {"exit_code": turn.exit_code})
            return turn.exit_code
        answer = ""

    try:
        if answer:
            if answer.strip() == "/exit":
                session_store.append_event("session.ended", {"exit_code": 0})
                return 0
            context.append_user_text(f"{answer}\n{current_prompt}" if current_prompt else answer)

        while True:
            try:
                reply = complete(client, context, session_store)
            except RuntimeError as exc:
                session_store.append_event("runtime.error", {"text": str(exc)})
                session_store.append_event("session.ended", {"exit_code": 1, "error": str(exc)})
                return 1
            context.append_assistant_text(reply)
            control = control_bytes(reply)
            if control is not None:
                bridge.send_bytes(control)
                wait_for_prompt = True
            else:
                bridge.send_text(reply)
                wait_for_prompt = False
            turn = read_turn(
                bridge,
                target.detector,
                current_prompt,
                expect_prompt=wait_for_prompt,
            )
            current_prompt = turn.prompt
            if turn.output.strip():
                context.append_user_text(turn.output)
            if turn.exit_code is not None:
                session_store.append_event("session.ended", {"exit_code": turn.exit_code})
                return turn.exit_code
    finally:
        bridge.terminate()
        bridge.close()
        tell_server.close()


def complete(client: LLMClient, context: ContextManager, session_store: SessionStore) -> str:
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
    detector: object | None,
    current_prompt: str,
    expect_prompt: bool = False,
) -> TurnResult:
    chunks: list[str] = []

    while True:
        frame = bridge.read_frame()
        text = frame.text
        prompt = ""
        if detector is not None:
            text, prompt = detect_hard_boundary(detector, frame)
            current_prompt = prompt or current_prompt
        if text:
            chunks.append(text)
            if detector is not None and prompt:
                break
        if frame.reason == "eof":
            return TurnResult(
                output="\n".join(part for part in chunks if part.strip()),
                prompt=current_prompt,
                exit_code=bridge.wait(),
            )
        if frame.reason == "idle":
            if detector is not None and not prompt:
                if expect_prompt:
                    continue
                if not any(part.strip() for part in chunks):
                    continue
            break
    return TurnResult(
        output="\n".join(part for part in chunks if part.strip()),
        prompt=current_prompt,
        exit_code=None,
    )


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
