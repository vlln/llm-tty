from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector, resolve_target
from .context import ContextManager
from .llm_client import LLMClient, LLMError
from .pty_bridge import PTYBridge
from .session_store import SessionStore
from .tell_server import TellHub, TellServer


@dataclass
class TurnResult:
    output: str
    prompt: str
    exit_code: int | None


def read_turn(
    bridge: PTYBridge,
    detector: PromptDetector,
    current_prompt: str,
    expect_prompt: bool = False,
) -> TurnResult:
    chunks: list[str] = []
    while True:
        frame = bridge.read_frame(boundary_checker=detector.detect)
        prompt = frame.boundary or detector.detect(frame.text)
        current_prompt = prompt or current_prompt
        
        if frame.text:
            chunks.append(frame.text)
            if frame.reason == "boundary":
                break
                
        if frame.reason == "eof":
            output = "\n".join(part for part in chunks if part.strip())
            return TurnResult(output=output, prompt=current_prompt, exit_code=bridge.wait())
            
        if frame.reason == "idle":
            if expect_prompt and not any(part.strip() for part in chunks):
                continue
            break
            
    output = "\n".join(part for part in chunks if part.strip())
    return TurnResult(output=output, prompt=current_prompt, exit_code=None)


def run_session(
    prompt: str,
    command: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> int:
    target = resolve_target(command)
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    session_store.append_event("session.started", {"command": target.command})
    
    # 启动动态端口的通信服务器
    tell_server = TellServer(hub=tell_hub)
    tell_server.start()
    tell_url = f"127.0.0.1:{tell_server.port}"
    target.env["LLM_TTY_TELL_URL"] = tell_url
    
    # 动态注水（Runtime Injection）：将随机分配的实际端口替换进 SYSTEM.md 覆盖硬编码
    system_prompt = (project_root / "SYSTEM.md").read_text(encoding="utf-8").strip()
    system_prompt = system_prompt.replace("127.0.0.1:9595", tell_url)
    compact_prompt = (project_root / "COMPACT.md").read_text(encoding="utf-8").strip()
    
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda msgs: client.complete([{"role": "system", "content": compact_prompt}, *msgs]),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
    )
    
    bridge = PTYBridge(command=target.command, env=target.env, event_writer=session_store.append_event)
    bridge.start()
    
    startup_frame = bridge.read_frame(boundary_checker=detector.detect)
    current_prompt = startup_frame.boundary or detector.detect(startup_frame.text)
    
    answer = prompt.strip()
    if answer:
        if answer == "/exit":
            return finish_session(session_store, 0)
        context.append("user", f"{answer}\n{current_prompt}" if current_prompt else answer)
    else:
        initial_tell = f'curl -X POST {tell_url} -d "tell=已就绪，请下达任务。"'
        context.append("assistant", initial_tell)
        bridge.send_text(initial_tell)
        turn = read_turn(bridge, detector, current_prompt, expect_prompt=True)
        current_prompt = turn.prompt
        if turn.output.strip():
            context.append("user", turn.output)
        if turn.exit_code is not None:
            return finish_session(session_store, turn.exit_code)

    try:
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
                
            turn = read_turn(bridge, detector, current_prompt, expect_prompt=wait_for_prompt)
            current_prompt = turn.prompt
            if turn.output.strip():
                context.append("user", turn.output)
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
