from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
import socket

from .boundary_detectors import HARD_BOUNDARY_PATTERNS, PromptDetector
from .context import ContextManager
from .environment import resolve_environment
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
    env_name: str,
    program: str | None,
    bootstrap: str | None,
    cwd: str | None,
    docker_container: str | None,
    docker_tell_host: str | None,
    ssh_host: str | None,
    ssh_launcher: str | None,
    ssh_control_path: str | None,
    project_root: Path,
    tell_hub: TellHub,
    session_store: SessionStore,
) -> int:
    detector = PromptDetector(HARD_BOUNDARY_PATTERNS)
    
    # 先启动本地 tell 服务，再据此解析执行环境中的可达地址
    tell_server = TellServer(hub=tell_hub)
    tell_server.start()
    ssh_tell_port = _find_free_port() if env_name == "ssh" else None
    environment = resolve_environment(
        env_name=env_name,
        program_text=program,
        bootstrap_text=bootstrap,
        docker_container=docker_container,
        docker_tell_host=docker_tell_host,
        ssh_host=ssh_host,
        ssh_launcher=ssh_launcher,
        ssh_control_path=ssh_control_path,
        cwd=cwd,
        tell_port=tell_server.port,
        ssh_tell_port=ssh_tell_port,
    )
    if environment.tell_server_host != tell_server.host:
        tell_server.close()
        tell_server = TellServer(hub=tell_hub, port=tell_server.port, host=environment.tell_server_host)
        tell_server.start()
    session_store.append_event(
        "session.started",
        {"command": environment.command, "environment": environment.display_name},
    )
    
    system_prompt = (project_root / "SYSTEM.md").read_text(encoding="utf-8").strip()
    system_prompt = "\n\n".join([system_prompt, environment.prompt_text])
    compact_prompt = (project_root / "COMPACT.md").read_text(encoding="utf-8").strip()
    
    client = LLMClient()
    context = ContextManager(
        summarize_fn=lambda msgs: client.complete([{"role": "system", "content": compact_prompt}, *msgs]),
        session_store=session_store,
        initial_messages=[{"role": "system", "content": system_prompt}],
    )
    
    bridge = PTYBridge(
        command=environment.command,
        env=environment.env,
        cwd=environment.cwd,
        event_writer=session_store.append_event,
    )
    try:
        bridge.start()

        startup_frame = bridge.read_frame(boundary_checker=detector.detect)
        current_prompt = startup_frame.boundary or detector.detect(startup_frame.text)

        answer = prompt.strip()
        if answer:
            if answer == "/exit":
                return finish_session(session_store, 0)
            context.append("user", f"{answer}\n{current_prompt}" if current_prompt else answer)
        else:
            if environment.ready_command is not None:
                context.append("assistant", environment.ready_command)
                bridge.send_text(environment.ready_command)
                turn = read_turn(bridge, detector, current_prompt, expect_prompt=True)
                current_prompt = turn.prompt
                if turn.output.strip():
                    context.append("user", turn.output)
                if turn.exit_code is not None:
                    return finish_session(session_store, turn.exit_code)

        while True:
            try:
                reply = complete(client, context)
            except RuntimeError as exc:
                session_store.append_event("runtime.error", {"text": str(exc)})
                return finish_session(session_store, 1, error=str(exc))

            effective_reply, escape_wait = truncate_after_escape(reply, environment.escape_marker)
            context.append("assistant", effective_reply)
            control = control_bytes(effective_reply)
            
            if control is not None:
                bridge.send_bytes(control)
                wait_for_prompt = True
            else:
                bridge.send_text(effective_reply)
                wait_for_prompt = escape_wait
                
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


def truncate_after_escape(reply: str, escape_marker: str) -> tuple[str, bool]:
    lines = reply.splitlines()
    if not lines:
        return reply, False
    kept: list[str] = []
    for line in lines:
        kept.append(line)
        if is_escape_line(line, escape_marker):
            return "\n".join(kept), True
    return reply, False


def is_escape_line(line: str, escape_marker: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and ("LLM_TTY_TELL_URL" in stripped or escape_marker in stripped)


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
