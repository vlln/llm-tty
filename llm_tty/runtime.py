from __future__ import annotations

import time
from pathlib import Path

from .context import ContextManager
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .boundary_detectors import (
    boundary_checker_for,
    read_turn,
    resolve_target,
)
from .tell_server import TellHub, TellServer


def run_session(
    prompt: str,
    command: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> int:
    target = resolve_target(command)
    session_store.append_event("session.started", {"command": target.command})
    system_prompt = (project_root / "SYSTEM.md").read_text(encoding="utf-8").strip()
    compact_prompt = (project_root / "COMPACT.md").read_text(encoding="utf-8").strip()
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda messages: client.complete([{"role": "system", "content": compact_prompt}, *messages]),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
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
    startup_frame = bridge.read_frame(boundary_checker=boundary_checker_for(target.detector))
    startup = startup_frame.text
    current_prompt = startup_frame.boundary or (target.detector.detect(startup) if target.detector is not None else "")
    if prompt.strip():
        answer = prompt.strip()
    else:
        context.append("assistant", initial_tell)
        bridge.send_text(initial_tell)
        turn = read_turn(
            bridge,
            target.detector,
            current_prompt,
            expect_prompt=True,
        )
        current_prompt = turn.prompt
        append_turn_output(context, turn.output)
        if turn.exit_code is not None:
            return finish_session(session_store, turn.exit_code)
        answer = ""

    try:
        if answer:
            if answer == "/exit":
                return finish_session(session_store, 0)
            context.append("user", f"{answer}\n{current_prompt}" if current_prompt else answer)

        while True:
            try:
                reply = complete(client, context)
            except RuntimeError as exc:
                session_store.append_event("runtime.error", {"text": str(exc)})
                return finish_session(session_store, 1, error=str(exc))
            context.append("assistant", reply)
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
            append_turn_output(context, turn.output)
            if turn.exit_code is not None:
                return finish_session(session_store, turn.exit_code)
    finally:
        bridge.terminate()
        bridge.close()
        tell_server.close()


def complete(client: LLMClient, context: ContextManager) -> str:
    context.compact_if_needed()
    last_error: Exception | None = None
    for _ in range(3):
        try:
            reply = client.complete(context.messages()).strip()
            if reply:
                return reply
            last_error = RuntimeError("LLM returned an empty reply")
            time.sleep(1)
        except LLMError as exc:
            last_error = exc
            time.sleep(1)
    raise RuntimeError(f"LLM request failed after retries: {last_error}")


def append_turn_output(context: ContextManager, output: str) -> None:
    if output.strip():
        context.append("user", output)


def finish_session(session_store: SessionStore, exit_code: int, error: str | None = None) -> int:
    data: dict[str, object] = {"exit_code": exit_code}
    if error is not None:
        data["error"] = error
    session_store.append_event("session.ended", data)
    return exit_code


def control_bytes(reply: str) -> bytes | None:
    normalized = reply.strip().upper().replace(" ", "").replace("-", "")
    if normalized in {"CTRLC", "^C"}:
        return b"\x03"
    if normalized in {"CTRLD", "^D"}:
        return b"\x04"
    if normalized in {"CTRLZ", "^Z"}:
        return b"\x1a"
    return None
